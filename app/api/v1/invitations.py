from fastapi import APIRouter, HTTPException, Depends, status, BackgroundTasks
from typing import List
from pydantic import BaseModel
from shared.config.database import get_supabase_client
from shared.models.base import (
    InvitationCreate, Invitation, InvitationResponse,
    InvitedPatientRegistration, ValidateInvitationResponse,
    PatientCreationResponse
)
from supabase import Client
from app.api.v1.auth import get_current_user
from shared.services.whatsapp_service import whatsapp_service
import secrets
import string
import bcrypt
from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from shared.config.settings import get_settings

router = APIRouter(
    prefix="/invitations",
    tags=["invitations"]
)

settings = get_settings()

def generate_invitation_token(length: int = 32) -> str:
    """Generate a secure invitation token"""
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))

def hash_password(password: str) -> str:
    """Hash a password using bcrypt"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

async def send_invitation_whatsapp(phone_number: str, invitation_token: str, therapist_name: str):
    """Send invitation via WhatsApp using template"""
    try:
        # Create invitation link
        invitation_link = f"invited?token={invitation_token}"
        
        # Send WhatsApp template message
        whatsapp_service.send_invitation_template(phone_number, therapist_name, invitation_link)
        
        print(f"✅ Invitation WhatsApp sent successfully to {phone_number}")
            
    except Exception as e:
        print(f"❌ Error sending WhatsApp invitation to {phone_number}: {e}")
        # Don't raise exception - invitation was created successfully

async def send_invitation_email(email: str, invitation_token: str, therapist_name: str):
    """Send invitation email to patient"""
    try:
        # Create invitation link
        invitation_link = f"{settings.frontend_url}/register/invited?token={invitation_token}"
        
        # Email content
        subject = f"Invitación a YOY - Terapia con {therapist_name}"
        
        # HTML email template
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; margin: 0; padding: 20px; background-color: #f5f5f5;">
            <div style="max-width: 600px; margin: 0 auto; background-color: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1);">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2563eb; margin: 0;">YOY</h1>
                    <p style="color: #6b7280; font-size: 16px;">Plataforma de Terapia</p>
                </div>
                
                <h2 style="color: #1f2937;">¡Hola!</h2>
                
                <p style="color: #374151; font-size: 16px; line-height: 1.6;">
                    Has sido invitado(a) por <strong>{therapist_name}</strong> a unirte a la plataforma YOY para tu proceso terapéutico.
                </p>
                
                <p style="color: #374151; font-size: 16px; line-height: 1.6;">
                    Para crear tu cuenta y comenzar, haz clic en el siguiente botón:
                </p>
                
                <div style="text-align: center; margin: 30px 0;">
                    <a href="{invitation_link}" 
                       style="background-color: #2563eb; color: white; padding: 12px 30px; text-decoration: none; border-radius: 6px; font-weight: bold; display: inline-block;">
                        Crear mi cuenta
                    </a>
                </div>
                
                <p style="color: #6b7280; font-size: 14px;">
                    Este enlace es válido por 7 días. Si no puedes hacer clic en el botón, copia y pega este enlace en tu navegador:
                </p>
                
                <p style="color: #6b7280; font-size: 14px; word-break: break-all; background-color: #f9fafb; padding: 10px; border-radius: 4px;">
                    {invitation_link}
                </p>
                
                <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 30px 0;">
                
                <p style="color: #9ca3af; font-size: 12px; text-align: center;">
                    Si no esperabas esta invitación, puedes ignorar este mensaje.<br>
                    © 2024 YOY Platform. Todos los derechos reservados.
                </p>
            </div>
        </body>
        </html>
        """
        
        # Plain text version
        text_body = f"""
        ¡Hola!

        Has sido invitado(a) por {therapist_name} a unirte a la plataforma YOY para tu proceso terapéutico.

        Para crear tu cuenta, visita este enlace:
        {invitation_link}

        Este enlace es válido por 7 días.

        Si no esperabas esta invitación, puedes ignorar este mensaje.

        Saludos,
        El equipo de YOY
        """

        # Check if SMTP is configured
        if not settings.smtp_username or not settings.smtp_password:
            print(f"=== INVITATION EMAIL (SMTP NOT CONFIGURED) ===")
            print(f"TO: {email}")
            print(f"FROM: {therapist_name}")
            print(f"SUBJECT: {subject}")
            print(f"LINK: {invitation_link}")
            print(f"==============================================")
            return

        # Send email via SMTP
        msg = MIMEMultipart('alternative')
        # This sets the "From" field of the email to show a friendly name and the sender's email address.
        # For example, it will look like: "YOY Platform <noreply@example.com>"
        msg['From'] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
        msg['To'] = email
        msg['Subject'] = subject

        # Add both plain text and HTML versions
        part1 = MIMEText(text_body, 'plain', 'utf-8')
        part2 = MIMEText(html_body, 'html', 'utf-8')
        
        msg.attach(part1)
        msg.attach(part2)

        # Send the email
        with smtplib.SMTP(settings.smtp_server, settings.smtp_port) as server:
            server.starttls()
            server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
            
        print(f"✅ Invitation email sent successfully to {email}")
            
    except Exception as e:
        print(f"❌ Error sending invitation email to {email}: {e}")
        # Don't raise exception - invitation was created successfully

@router.post("/send", response_model=InvitationResponse)
async def send_invitation(
    invitation_data: InvitationCreate,
    background_tasks: BackgroundTasks,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Send invitation to a patient"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can send invitations."
        )
    
    therapist_id = current_user.get('id')
    if not therapist_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Validate that either email or phone_number is provided
        if not invitation_data.email and not invitation_data.phone_number:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either email or phone_number must be provided."
            )

        # Check if user already exists (by email if provided)
        if invitation_data.email:
            existing_user = supabase.table("users").select("id").eq("email", invitation_data.email).execute()
            if existing_user.data:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"A user with email {invitation_data.email} already exists."
                )

        # Check if there's already a pending invitation from this therapist
        query = supabase.table("invitations").select("*").eq("therapist_id", therapist_id).eq("status", "pending")
        
        if invitation_data.email:
            query = query.eq("email", invitation_data.email)
        elif invitation_data.phone_number:
            query = query.eq("phone_number", invitation_data.phone_number)
            
        existing_invitation = query.execute()
        if existing_invitation.data:
            contact_info = invitation_data.email or invitation_data.phone_number
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"There is already a pending invitation for {contact_info}."
            )

        # Generate invitation token and expiration date
        invitation_token = generate_invitation_token()
        expires_at = datetime.utcnow() + timedelta(days=7)
        
        # Create invitation record
        invitation_record = {
            "therapist_id": therapist_id,
            "email": invitation_data.email,
            "phone_number": invitation_data.phone_number,
            "invitation_token": invitation_token,
            "status": "pending",
            "expires_at": expires_at.isoformat()
        }
        
        invitation_response = supabase.table("invitations").insert(invitation_record).execute()
        if not invitation_response.data:
            raise HTTPException(status_code=500, detail="Failed to create invitation.")
        
        created_invitation = invitation_response.data[0]
        
        # Send invitation in background (email or WhatsApp)
        therapist_name = current_user.get('name', 'tu terapeuta')
        
        if invitation_data.email:
            background_tasks.add_task(send_invitation_email, invitation_data.email, invitation_token, therapist_name)
        elif invitation_data.phone_number:
            background_tasks.add_task(send_invitation_whatsapp, invitation_data.phone_number, invitation_token, therapist_name)
        
        contact_info = invitation_data.email or invitation_data.phone_number
        return InvitationResponse(
            id=created_invitation['id'],
            email=invitation_data.email or "",
            status=created_invitation['status'],
            created_at=created_invitation['created_at'],
            expires_at=created_invitation['expires_at'],
            message=f"Invitation sent successfully to {contact_info}!"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error sending invitation: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/validate/{token}", response_model=ValidateInvitationResponse)
async def validate_invitation_token(
    token: str,
    supabase: Client = Depends(get_supabase_client)
):
    """Validate invitation token and return invitation details"""
    try:
        # Get invitation with therapist info
        invitation_response = supabase.table("invitations").select(
            "*, users(name)"
        ).eq("invitation_token", token).eq("status", "pending").execute()
        
        if not invitation_response.data:
            return ValidateInvitationResponse(
                valid=False,
                email="",
                phone_number="",
                therapist_name="",
                message="Invalid or expired invitation token."
            )
        
        invitation = invitation_response.data[0]
        
        # Check if invitation has expired
        try:
            expires_at_str = invitation['expires_at']
            # Handle different datetime formats from Supabase
            if expires_at_str.endswith('Z'):
                expires_at_str = expires_at_str.replace('Z', '+00:00')
            elif not expires_at_str.endswith('+00:00') and 'T' in expires_at_str:
                expires_at_str = expires_at_str + '+00:00'
            
            expires_at = datetime.fromisoformat(expires_at_str)
            current_time = datetime.utcnow()
            
            print(f"Comparing: current={current_time} vs expires={expires_at.replace(tzinfo=None)}")
            
            if current_time > expires_at.replace(tzinfo=None):
                # Mark as expired
                supabase.table("invitations").update({"status": "expired"}).eq("id", invitation['id']).execute()
                return ValidateInvitationResponse(
                    valid=False,
                    email="",
                    phone_number="",
                    therapist_name="",
                    message="This invitation has expired."
                )
        except Exception as dt_error:
            print(f"Error parsing datetime '{invitation['expires_at']}': {dt_error}")
            # Don't fail validation due to datetime parsing issues
            pass
        
        therapist_name = invitation['users']['name'] if invitation['users'] else 'tu terapeuta'
        
        return ValidateInvitationResponse(
            valid=True,
            email=invitation['email'] or "",
            phone_number=invitation['phone_number'] or "",
            therapist_name=therapist_name,
            message="Valid invitation."
        )
        
    except Exception as e:
        print(f"Error validating invitation: {e}")
        return ValidateInvitationResponse(
            valid=False,
            email="",
            phone_number="",
            therapist_name="",
            message="Error validating invitation token."
        )

@router.post("/register", response_model=PatientCreationResponse)
async def register_invited_patient(
    registration_data: InvitedPatientRegistration,
    supabase: Client = Depends(get_supabase_client)
):
    """Register a patient using invitation token"""
    try:
        # Validate invitation token
        invitation_response = supabase.table("invitations").select(
            "*, users(name)"
        ).eq("invitation_token", registration_data.invitation_token).eq("status", "pending").execute()
        
        if not invitation_response.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired invitation token."
            )
        
        invitation = invitation_response.data[0]
        
        # Check if invitation has expired
        expires_at_str = invitation['expires_at']
        if expires_at_str.endswith('Z'):
            expires_at_str = expires_at_str.replace('Z', '+00:00')
        expires_at = datetime.fromisoformat(expires_at_str)
        if datetime.utcnow() > expires_at.replace(tzinfo=None):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This invitation has expired."
            )
        
        # Determine email based on invitation type
        user_email = invitation['email'] if invitation['email'] else registration_data.email if hasattr(registration_data, 'email') else None
        
        if not user_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email is required for registration."
            )
        
        # Check if user already exists
        existing_user = supabase.table("users").select("id").eq("email", user_email).execute()
        if existing_user.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A user with this email already exists."
            )
        
        # Hash password
        hashed_password = hash_password(registration_data.password)
        
        # Create user account (only authentication fields)
        user_data = {
            "email": user_email,
            "name": f"{registration_data.nombre} {registration_data.apellido}",
            "role": "paciente",
            "contrasenia": hashed_password,
            "must_change_password": False  # Invited patients set their own password, so no need to force change
        }
        
        user_response = supabase.table("users").insert(user_data).execute()
        if not user_response.data:
            raise HTTPException(status_code=500, detail="Failed to create user account.")
        
        created_user = user_response.data[0]
        
        # Create patient record (all personal information)
        patient_record_data = {
            "user_id": created_user['id'],
            "email": invitation['email'],  # Store email in paciente table too
            "nombre": registration_data.nombre,
            "apellido": registration_data.apellido,
            "telefono": registration_data.telefono,  # Store phone in paciente table
            "whatsapp_mensajeria_consentimiento": bool(registration_data.whatsapp_mensajeria_consentimiento) if registration_data.whatsapp_mensajeria_consentimiento is not None else False,
            "edad": registration_data.edad,
            "fecha_nacimiento": registration_data.fecha_nacimiento,
            "estado_civil": registration_data.estado_civil,
            "profesion_ocupacion": registration_data.profesion_ocupacion,
            "nivel_escolaridad": registration_data.nivel_escolaridad,
            "ha_hecho_terapia": registration_data.ha_hecho_terapia,
            "ha_hecho_psicodelicos": registration_data.ha_hecho_psicodelicos,
            "ha_hecho_constelaciones": registration_data.ha_hecho_constelaciones,
            "propuesta_terapia": registration_data.propuesta_terapia,
            "tipo_servicio": registration_data.tipo_servicio,
            "fecha_ingreso": datetime.now().date().isoformat(),
            "estado_terapia": "activo",
            "total_sesiones": 0,
            "total_tiempo_minutos": 0
        }
        
        patient_response = supabase.table("paciente").insert(patient_record_data).execute()
        if not patient_response.data:
            # Rollback user creation
            supabase.table("users").delete().eq("id", created_user['id']).execute()
            raise HTTPException(status_code=500, detail="Failed to create patient record.")
        
        created_patient = patient_response.data[0]
        
        # Create therapist-patient relationship
        relation_data = {"user_id": invitation['therapist_id'], "paciente_id": created_patient['id']}
        relation_response = supabase.table("users_paciente").insert(relation_data).execute()
        
        if not relation_response.data:
            # Rollback
            supabase.table("paciente").delete().eq("id", created_patient['id']).execute()
            supabase.table("users").delete().eq("id", created_user['id']).execute()
            raise HTTPException(status_code=500, detail="Failed to link patient to therapist.")
        
        # Mark invitation as accepted
        supabase.table("invitations").update({"status": "accepted"}).eq("id", invitation['id']).execute()
        
        # Send WhatsApp first message if consent is given and phone number exists
        if created_patient.get('whatsapp_mensajeria_consentimiento') and registration_data.telefono:
            try:
                whatsapp_service.send_first_message_template(registration_data.telefono)
            except Exception as e:
                print(f"Warning: Failed to send WhatsApp first message to {registration_data.telefono}: {e}")
                # Don't fail patient registration if WhatsApp message fails
        
        return PatientCreationResponse(
            patient_id=created_patient['id'],
            user_id=created_user['id'],
            email=user_email,  # Use the determined email instead of invitation['email']
            temporary_password="",  # User set their own password
            message="Patient registered successfully through invitation!"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error registering invited patient: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[Invitation])
async def get_therapist_invitations(
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get all invitations sent by the current therapist"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can view invitations."
        )
    
    therapist_id = current_user.get('id')
    try:
        invitations_response = supabase.table("invitations").select("*").eq("therapist_id", therapist_id).order("created_at", desc=True).execute()
        return invitations_response.data or []
    except Exception as e:
        print(f"Error getting invitations: {e}")
        raise HTTPException(status_code=400, detail="Error retrieving invitations.")

@router.delete("/{invitation_id}")
async def cancel_invitation(
    invitation_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Cancel a pending invitation"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can cancel invitations."
        )
    
    therapist_id = current_user.get('id')
    try:
        # Verify invitation belongs to current therapist and is pending
        invitation_response = supabase.table("invitations").select("*").eq("id", invitation_id).eq("therapist_id", therapist_id).eq("status", "pending").execute()
        
        if not invitation_response.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invitation not found or cannot be cancelled."
            )
        
        # Update status to cancelled
        supabase.table("invitations").update({"status": "cancelled"}).eq("id", invitation_id).execute()
        
        return {"message": "Invitation cancelled successfully."}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error cancelling invitation: {e}")
        raise HTTPException(status_code=400, detail="Error cancelling invitation.")

@router.post("/test-email")
async def test_email():
    """Test email sending (remove in production)"""
    try:
        await send_invitation_email("test@example.com", "test-token", "Dr. Test")
        return {"message": "Test email sent successfully"}
    except Exception as e:
        return {"error": str(e)}
