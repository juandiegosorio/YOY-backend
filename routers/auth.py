from fastapi import APIRouter, Depends, HTTPException, status, Body
from fastapi.security import OAuth2PasswordBearer
from google.oauth2 import id_token # Keep for now, might remove if not used elsewhere
from google.auth.transport import requests as google_auth_requests # Renamed to avoid conflict
from datetime import datetime, timedelta
from jose import JWTError, jwt
from typing import Optional
from models import User, UserCreate, Token, TokenData
from supabase import create_client, Client
from config import get_settings
from pydantic import BaseModel
import bcrypt
import httpx # Added for making HTTP requests to Google API

class GoogleAuthRequest(BaseModel):
    token: str # This will be the Google Access Token
    role: str

router = APIRouter(prefix="/api/auth", tags=["auth"])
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
ACCESS_TOKEN_EXPIRE_MINUTES = 30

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

@router.post("/google", response_model=Token)
async def google_auth(request: GoogleAuthRequest):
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

        if not all([google_user_id, email, name]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing user information from Google token"
            )

        # Get or create user
        response = supabase.table("users").select("*").eq("google_id", google_user_id).execute()
        
        if not response.data:
            # Check if user exists with this email but different google_id (e.g., registered with email/password)
            email_response = supabase.table("users").select("*").eq("email", email).execute()
            if email_response.data:
                # User exists with this email, link Google ID if not already linked
                existing_user = email_response.data[0]
                if not existing_user.get("google_id"):
                    updated_user_data = {"google_id": google_user_id}
                    if existing_user.get("role") != request.role: # also update role if different
                        updated_user_data["role"] = request.role
                    
                    update_response = supabase.table("users").update(updated_user_data).eq("id", existing_user["id"]).execute()
                    if not update_response.data:
                        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to link Google account.")
                    user = update_response.data[0]
                else: # Google ID already linked, or email associated with another Google ID
                    user = existing_user # Proceed with existing user
            else:
                # Create new user
                new_user_payload = {
                    "email": email,
                    "name": name,
                    "google_id": google_user_id,
                    "role": request.role,
                    "contrasenia": None # No password for Google sign-in
                }
                try:
                    response = supabase.table("users").insert(new_user_payload).execute()
                    if not response.data:
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Failed to create user"
                        )
                    user = response.data[0]
                except Exception as e:
                    print(f"Error creating user: {str(e)}")
                    # Check if it's a unique constraint violation for email
                    if "unique constraint" in str(e) and "users_email_key" in str(e):
                         raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Email {email} already registered. Try logging in."
                        )
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to create user"
                    )
        else:
            user = response.data[0]
            # Update role if it's different
            if user.get('role') != request.role:
                try:
                    update_response = supabase.table("users").update({"role": request.role}).eq("id", user['id']).execute()
                    if not update_response.data:
                         raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update user role.")
                    user = update_response.data[0] # use the updated user data
                except Exception as e:
                    print(f"Error updating user role: {str(e)}")
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to update user role"
                    )

        # Create access token for our application
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user['email'], "user_id": user['id'], "role": user['role']}, # Include user_id and role in token
            expires_delta=access_token_expires
        )
        
        return {"access_token": access_token, "token_type": "bearer"}

    except HTTPException as e: # Re-raise HTTPExceptions directly
        raise e
    except Exception as e:
        print(f"Unexpected error in Google auth: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during Google authentication"
        )

@router.get("/me", response_model=User)
async def read_users_me(current_user: dict = Depends(get_current_user)):
    return current_user 

class UserRegisterRequest(BaseModel):
    email: str
    name: str
    contrasenia: str # Password
    role: str = "patient" # Default role for this registration

class UserLoginRequest(BaseModel):
    email: str
    contrasenia: str # Password

@router.post("/register/patient", response_model=Token) # Changed response_model to Token
async def register_patient(user_data: UserRegisterRequest):
    # Check if user already exists
    response = supabase.table("users").select("id").eq("email", user_data.email).execute()
    if response.data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    # Hash the password
    hashed_password = bcrypt.hashpw(user_data.contrasenia.encode('utf-8'), bcrypt.gensalt())

    new_user_data = {
        "email": user_data.email,
        "name": user_data.name,
        "contrasenia": hashed_password.decode('utf-8'), # Store as string
        "role": user_data.role, # Should be 'paciente' from request or default
        "google_id": None # Explicitly None for password registration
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
            data={"sub": created_user['email'], "user_id": created_user['id'], "role": created_user['role']}, # Include user_id and role
            expires_delta=access_token_expires
        )
        
        return {"access_token": access_token, "token_type": "bearer"}
    except Exception as e:
        print(f"Error creating patient: {str(e)}")
        # Check if it's a unique constraint violation for email
        if "unique constraint" in str(e) and "users_email_key" in str(e):
                raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Email {user_data.email} already registered."
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create patient account."
        )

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
        data={"sub": user['email'], "user_id": user['id'], "role": user['role']}, # Include user_id and role
        expires_delta=access_token_expires
    )
    
    return {"access_token": access_token, "token_type": "bearer"}