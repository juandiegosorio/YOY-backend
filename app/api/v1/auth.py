from fastapi import APIRouter, Depends, HTTPException, status, Body, Request
from fastapi.security import OAuth2PasswordBearer
from google.oauth2 import id_token # Keep for now, might remove if not used elsewhere
from google.auth.transport import requests as google_auth_requests # Renamed to avoid conflict
from datetime import datetime, timedelta, timezone
datetime.now(timezone.utc)
from jose import JWTError, jwt
from typing import Optional
from shared.models.base import User, UserCreate, Token, TokenData 
from supabase import create_client, Client
from shared.config.settings import get_settings
from pydantic import BaseModel
import bcrypt
import httpx # Added for making HTTP requests to Google API
import secrets
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi import BackgroundTasks
from shared.models.base import PasswordResetRequest, PasswordResetBody, ChangePasswordBody

class GoogleAuthRequest(BaseModel):
    token: str # This will be the Google Access Token
    role: str

router = APIRouter(prefix="/auth", tags=["auth"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# Initialize settings
settings = get_settings()

# Initialize Supabase client
supabase: Client = create_client(
    settings.supabase_url,
    settings.supabase_key
)

# JWT settings
SECRET_KEY = settings.jwt_secret_key
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        user_id: str = payload.get("user_id") # Expect user_id in token
        role: str = payload.get("role") # Expect role in token

        if email is None or user_id is None or role is None:
            raise credentials_exception
        # TokenData could be expanded or this logic adjusted if more fields from token are needed directly
        # For now, we'll fetch the full user details from DB based on user_id or email
    except JWTError:
        raise credentials_exception
    
    # Get user from database using user_id for more specificity
    response = supabase.table("users").select("*").eq("id", user_id).execute()
    if not response.data:
        # Fallback or stricter check: if user_id not found, or email mismatch, token is invalid
        response_email = supabase.table("users").select("*").eq("email", email).execute()
        if not response_email.data : # or response_email.data[0]['id'] != user_id:
             raise credentials_exception
        user = response_email.data[0]
    else:
        user = response.data[0]

    # Ensure the role in the token matches the role in the database for consistency
    if user.get('role') != role:
        raise credentials_exception # Role mismatch, token might be stale or tampered

    return user # Return the full user dict from database

@router.post("/google-login", response_model=Token)
async def google_login(request: GoogleAuthRequest):
    try:
        # Use the access token to get user info from Google
        async with httpx.AsyncClient() as client:
            google_response = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {request.token}"}
            )
        
        if google_response.status_code != 200:
            print(f"Error fetching user info from Google: {google_response.text}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not fetch user info from Google"
            )
        
        idinfo = google_response.json()

        # 'sub' is the Google user ID, 'email' and 'name' should also be present
        google_user_id = idinfo.get('sub')
        email = idinfo.get('email')
        name = idinfo.get('name')
        avatar_url = idinfo.get('picture')  # Get profile picture URL

        if not all([google_user_id, email, name]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing user information from Google token"
            )

        # First, try to find user by Google ID
        response = supabase.table("users").select("*").eq("google_id", google_user_id).execute()
        
        user = None
        if response.data:
            user = response.data[0]
        else:
            # If not found by Google ID, check by email (for users who might have registered with email first)
            email_response = supabase.table("users").select("*").eq("email", email).execute()
            if email_response.data:
                existing_user = email_response.data[0]
                # Link Google ID to existing user if not already linked
                if not existing_user.get("google_id"):
                    update_data = {"google_id": google_user_id}
                    if avatar_url:
                        update_data["avatar_url"] = avatar_url
                    update_response = supabase.table("users").update(update_data).eq("id", existing_user["id"]).execute()
                    if update_response.data:
                        user = update_response.data[0]
                    else:
                        user = existing_user
                else:
                    user = existing_user

        # If no user found, reject login
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found. Please register first."
            )

        # Verify role matches (optional - you might want to allow role updates)
        if user.get('role') != request.role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User is registered as {user.get('role')}, not {request.role}"
            )

        # Create access token for our application
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user['email'], "user_id": user['id'], "role": user['role']},
            expires_delta=access_token_expires
        )
        
        return {"access_token": access_token, "token_type": "bearer"}

    except HTTPException as e:
        raise e
    except Exception as e:
        print(f"Unexpected error in Google login: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during Google login"
        )

# Google registration endpoint temporarily disabled - only invited users can register
# @router.post("/google-register", response_model=Token)
# async def google_register(request: GoogleAuthRequest):
#     try:
#         # Use the access token to get user info from Google
#         async with httpx.AsyncClient() as client:
#             google_response = await client.get(
#                 "https://www.googleapis.com/oauth2/v3/userinfo",
#                 headers={"Authorization": f"Bearer {request.token}"}
#             )
#         
#         if google_response.status_code != 200:
#             print(f"Error fetching user info from Google: {google_response.text}")
#             raise HTTPException(
#                 status_code=status.HTTP_401_UNAUTHORIZED,
#                 detail="Could not fetch user info from Google"
#             )
#         
#         idinfo = google_response.json()

#         # 'sub' is the Google user ID, 'email' and 'name' should also be present
#         google_user_id = idinfo.get('sub')
#         email = idinfo.get('email')
#         name = idinfo.get('name')
#         avatar_url = idinfo.get('picture')  # Get profile picture URL

#         if not all([google_user_id, email, name]):
#             raise HTTPException(
#                 status_code=status.HTTP_400_BAD_REQUEST,
#                 detail="Missing user information from Google token"
#             )

#         # Check if user already exists by Google ID
#         response = supabase.table("users").select("*").eq("google_id", google_user_id).execute()
#         
#         if response.data:
#             raise HTTPException(
#                 status_code=status.HTTP_400_BAD_REQUEST,
#                 detail="User already exists. Please login instead."
#             )

#         # Check if user exists with this email but different google_id
#         email_response = supabase.table("users").select("*").eq("email", email).execute()
#         if email_response.data:
#             existing_user = email_response.data[0]
#             if not existing_user.get("google_id"):
#                 # Link Google ID to existing email-registered user
#                 updated_user_data = {"google_id": google_user_id}
#                 if existing_user.get("role") != request.role:
#                     updated_user_data["role"] = request.role
#                 
#                 update_response = supabase.table("users").update(updated_user_data).eq("id", existing_user["id"]).execute()
#                 if not update_response.data:
#                     raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to link Google account.")
#                 user = update_response.data[0]
#             else:
#                 raise HTTPException(
#                     status_code=status.HTTP_400_BAD_REQUEST,
#                     detail="Email already registered with Google. Please login instead."
#                 )
#         else:
#             # Create new user
#             new_user_payload = {
#                 "email": email,
#                 "name": name,
#                 "google_id": google_user_id,
#                 "role": request.role,
#                 "contrasenia": None, # No password for Google sign-in
#                 "must_change_password": False,  # Google users don't need to change password
#                 "avatar_url": avatar_url  # Store profile picture URL
#             }
#             try:
#                 response = supabase.table("users").insert(new_user_payload).execute()
#                 if not response.data:
#                     raise HTTPException(
#                         status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
#                         detail="Failed to create user"
#                 )
#                 user = response.data[0]
#             except Exception as e:
#                 print(f"Error creating user: {str(e)}")
#                 # Check if it's a unique constraint violation for email
#                 if "unique constraint" in str(e) and "users_email_key" in str(e):
#                      raise HTTPException(
#                         status_code=status.HTTP_400_BAD_REQUEST,
#                         detail=f"Email {email} already registered. Try logging in."
#                     )
#                 raise HTTPException(
#                     status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
#                     detail="Failed to create user"
#                 )

#         # Create access token for our application
#         access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
#         access_token = create_access_token(
#             data={"sub": user['email'], "user_id": user['id'], "role": user['role']},
#             expires_delta=access_token_expires
#         )
#         
#         return {"access_token": access_token, "token_type": "bearer"}

#     except HTTPException as e:
#         raise e
#     except Exception as e:
#         print(f"Unexpected error in Google register: {str(e)}")
#         raise HTTPException(
#             status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
#             detail="An unexpected error occurred during Google registration"
#         )

# Keep the old endpoint for backward compatibility (optional)
@router.post("/google", response_model=Token)
async def google_auth(request: GoogleAuthRequest):
    """Deprecated: Use /google-login or /google-register instead"""
    # For now, redirect to register behavior to maintain compatibility
    return await google_register(request)

@router.get("/me", response_model=User)
async def read_users_me(current_user: dict = Depends(get_current_user)):
    return current_user

@router.get("/test-auth")
async def test_auth(current_user: dict = Depends(get_current_user)):
    """Simple endpoint to test if authentication is working"""
    return {"message": "Authentication working", "user": current_user} 

class UserRegisterRequest(BaseModel):
    email: str
    name: str
    contrasenia: str # Password
    role: str = "patient" # Default role for this registration

class UserLoginRequest(BaseModel):
    email: str
    contrasenia: str # Password

# Public registration endpoints temporarily disabled - only invited users can register
# @router.post("/register/patient", response_model=Token)
# async def register_patient(user_data: UserRegisterRequest):
#     # Force role to be patient for this endpoint
#     user_data.role = "paciente"
#     return await _register_user_with_email(user_data)

# @router.post("/register/therapist", response_model=Token)
# async def register_therapist(user_data: UserRegisterRequest):
#     # Force role to be therapist for this endpoint
#     user_data.role = "terapeuta"
#     return await _register_user_with_email(user_data)

# @router.post("/register", response_model=Token)
# async def register_user(user_data: UserRegisterRequest):
#     # Generic registration endpoint that accepts any role
#     return await _register_user_with_email(user_data)

async def _register_user_with_email(user_data: UserRegisterRequest):
    """Internal function to handle email registration logic"""
    # Check if user already exists
    response = supabase.table("users").select("id").eq("email", user_data.email).execute()
    if response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User already exists. Please login instead."
        )

    # Hash the password
    hashed_password = bcrypt.hashpw(user_data.contrasenia.encode('utf-8'), bcrypt.gensalt())

    new_user_data = {
        "email": user_data.email,
        "name": user_data.name,
        "contrasenia": hashed_password.decode('utf-8'), # Store as string
        "role": user_data.role,
        "google_id": None, # Explicitly None for password registration
        "must_change_password": False  # Users who register themselves don't need to change password
    }

    try:
        response = supabase.table("users").insert(new_user_data).execute()
        if not response.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create user"
            )
        created_user = response.data[0]
        # Create access token for the newly registered user
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": created_user['email'], "user_id": created_user['id'], "role": created_user['role']},
            expires_delta=access_token_expires
        )
        
        return {"access_token": access_token, "token_type": "bearer"}
    except Exception as e:
        print(f"Error creating user: {str(e)}")
        # Check if it's a unique constraint violation for email
        if "unique constraint" in str(e) and "users_email_key" in str(e):
                raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User already exists. Please login instead."
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create user account."
        )

async def send_password_reset_email(email: str, token: str):
    reset_link = f"{settings.frontend_url}/reset-password?token={token}"
    subject = "Restablecer contraseña - YOY"
    html_body = f"""
    <html><body>
    <h2>Restablecer tu contraseña</h2>
    <p>Haz clic en el siguiente enlace para restablecer tu contraseña. Este enlace es válido por 1 hora y solo puede usarse una vez.</p>
    <a href='{reset_link}'>Restablecer contraseña</a>
    <p>Si no solicitaste este cambio, ignora este correo.</p>
    </body></html>
    """
    text_body = f"Restablece tu contraseña: {reset_link}\nSi no solicitaste esto, ignora este correo."
    if not settings.smtp_username or not settings.smtp_password:
        print(f"=== PASSWORD RESET EMAIL (SMTP NOT CONFIGURED) ===\nTO: {email}\nLINK: {reset_link}\n==============================================")
        return
    msg = MIMEMultipart('alternative')
    msg['From'] = f"{settings.smtp_from_name} <{settings.smtp_username}>"
    msg['To'] = email
    msg['Subject'] = subject
    msg.attach(MIMEText(text_body, 'plain', 'utf-8'))
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))
    with smtplib.SMTP(settings.smtp_server, settings.smtp_port) as server:
        server.starttls()
        server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)

@router.post("/request-password-reset")
async def request_password_reset(data: PasswordResetRequest, background_tasks: BackgroundTasks):
    user_resp = supabase.table("users").select("id, email").eq("email", data.email).execute()
    if user_resp.data:
        user = user_resp.data[0]
        token = secrets.token_urlsafe(48)
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()        
        supabase.table("password_reset_tokens").insert({
            "user_id": user['id'],
            "token": token,
            "expires_at": expires_at,
            "used": False
        }).execute()
        background_tasks.add_task(send_password_reset_email, user['email'], token)
    # Always return 200 for security
    return {"message": "If the email exists, a reset link has been sent."}

@router.get("/verify-reset-token")
async def verify_reset_token(token: str):
    resp = supabase.table("password_reset_tokens").select("id, user_id, expires_at, used").eq("token", token).execute()
    if not resp.data:
        raise HTTPException(status_code=400, detail="Invalid token")
    record = resp.data[0]
    if record['used']:
        raise HTTPException(status_code=400, detail="Token already used")
    expires_at = datetime.fromisoformat(record['expires_at'])
    # If expires_at is naive, make it UTC; if it's already aware, do nothing
    if expires_at.tzinfo is None or expires_at.tzinfo.utcoffset(expires_at) is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Token expired")
    return {"valid": True}

@router.post("/reset-password")
async def reset_password(data: PasswordResetBody):
    resp = supabase.table("password_reset_tokens").select("id, user_id, expires_at, used").eq("token", data.token).execute()
    if not resp.data:
        raise HTTPException(status_code=400, detail="Invalid token")
    record = resp.data[0]
    if record['used']:
        raise HTTPException(status_code=400, detail="Token already used")
    expires_at = datetime.fromisoformat(record['expires_at'])
    # If expires_at is naive, make it UTC; if it's already aware, do nothing
    if expires_at.tzinfo is None or expires_at.tzinfo.utcoffset(expires_at) is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Token expired")
    
    # Mark token as used immediately for security, regardless of success/failure
    supabase.table("password_reset_tokens").update({"used": True}).eq("id", record['id']).execute()
    
    try:
        hashed = bcrypt.hashpw(data.new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        supabase.table("users").update({"contrasenia": hashed, "must_change_password": False}).eq("id", record['user_id']).execute()
        return {"message": "Password reset successful"}
    except Exception as e:
        # Token is already marked as used, so user will need to request a new one
        raise HTTPException(status_code=500, detail="Password reset failed. Please request a new reset link.")

@router.post("/change-password")
async def change_password(data: ChangePasswordBody, current_user: dict = Depends(get_current_user)):
    user = current_user
    
    # For patients who must change password, skip old password verification
    if user['role'] == 'paciente' and user.get('must_change_password', False):
        hashed = bcrypt.hashpw(data.new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        update_data = {"contrasenia": hashed, "must_change_password": False}
        supabase.table("users").update(update_data).eq("id", user['id']).execute()
        return {"message": "Password changed successfully"}
    else:
        # For regular password changes, verify old password
        if not data.old_password:
            raise HTTPException(status_code=400, detail="Old password is required")
        if not bcrypt.checkpw(data.old_password.encode('utf-8'), user['contrasenia'].encode('utf-8')):
            raise HTTPException(status_code=401, detail="Incorrect current password")
        hashed = bcrypt.hashpw(data.new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        update_data = {"contrasenia": hashed}
        if user['role'] == 'paciente':
            update_data["must_change_password"] = False
        supabase.table("users").update(update_data).eq("id", user['id']).execute()
        return {"message": "Password changed successfully"}

@router.post("/login/patient", response_model=Token)
async def login_patient(form_data: UserLoginRequest):
    # Get user from database
    response = supabase.table("users").select("*").eq("email", form_data.email).execute()
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    user = response.data[0]
    # Verify password
    stored_password = user.get("contrasenia")
    if not stored_password or not bcrypt.checkpw(form_data.contrasenia.encode('utf-8'), stored_password.encode('utf-8')):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    # Create access token
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user['email'], "user_id": user['id'], "role": user['role']},
        expires_delta=access_token_expires
    )
    # Return must_change_password for patients
    resp = {"access_token": access_token, "token_type": "bearer"}
    if user.get('role') == 'paciente':
        resp['must_change_password'] = user.get('must_change_password', False)
    return resp