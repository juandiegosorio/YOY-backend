from fastapi import APIRouter, HTTPException, Depends, status
from typing import List, Optional
from pydantic import BaseModel
from shared.config.database import get_supabase_client
from shared.models.base import Paciente, PacienteCreate, UnifiedPatientCreate, PatientCreationResponse, UnifiedPatientDisplay
from supabase import Client
from app.api.v1.auth import get_current_user
from shared.services.whatsapp_service import whatsapp_service
import secrets
import string
import bcrypt
from datetime import datetime

router = APIRouter(
    prefix="/pacientes",
    tags=["pacientes"]
)

# Patient profile endpoints - must come before parameterized routes
@router.get("/perfil")
async def get_patient_profile(
    current_user: dict = Depends(get_current_user),
    supabase: Client = Depends(get_supabase_client)
):
    """Get patient profile information from paciente table"""
    # Check for both 'paciente' and 'patient' roles (in case of different naming)
    if current_user.get('role') not in ['paciente', 'patient']:
        raise HTTPException(status_code=403, detail="Access denied - Only patients can access this endpoint")
    
    try:
        # Get patient data from paciente table using user_id
        response = supabase.table("paciente").select("*").eq("user_id", current_user['id']).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Patient profile not found")
        
        patient_data = response.data[0]
        
        # Combine with user data for complete profile
        user_response = supabase.table("users").select("email, name, avatar_url").eq("id", current_user['id']).execute()
        user_data = user_response.data[0] if user_response.data else {}
        
        # Get therapy information
        paciente_id = patient_data.get('id')
        terapeuta_asignado = "Por asignar"
        proxima_sesion = "Por programar"
        sesiones_completadas = 0
        ultima_sesion = None
        
        if paciente_id:
            # Get assigned therapist - users_paciente.user_id is the therapist's user_id
            terapeuta_response = supabase.table("users_paciente").select(
                "user_id, users(name)"
            ).eq("paciente_id", paciente_id).execute()
            
            if terapeuta_response.data:
                user_info = terapeuta_response.data[0].get('users', {})
                terapeuta_asignado = user_info.get('name', 'Terapeuta asignado')
            
            # Get sessions count and last session
            sesiones_response = supabase.table("sesion").select(
                "id, fecha, duracion_minutos"
            ).eq("paciente_id", paciente_id).execute()
            
            if sesiones_response.data:
                # Consider sessions as completed if they have a date
                sesiones_completadas = len([s for s in sesiones_response.data if s.get('fecha')])
                
                # Get last session (most recent date)
                sesiones_con_fecha = [s for s in sesiones_response.data if s.get('fecha')]
                if sesiones_con_fecha:
                    ultima_sesion = max(sesiones_con_fecha, key=lambda x: x.get('fecha', ''))
                    ultima_sesion = ultima_sesion.get('fecha')
            
            # Get next scheduled session (sessions with future dates)
            proxima_sesion_response = supabase.table("sesion").select(
                "fecha, duracion_minutos"
            ).eq("paciente_id", paciente_id).gte("fecha", datetime.now().date().isoformat()).order("fecha").limit(1).execute()
            
            if proxima_sesion_response.data:
                proxima_sesion_data = proxima_sesion_response.data[0]
                proxima_sesion = f"{proxima_sesion_data.get('fecha')} ({proxima_sesion_data.get('duracion_minutos', 0)} min)"
        
        return {
            "nombre": patient_data.get('nombre', ''),
            "apellido": patient_data.get('apellido', ''),
            "email": user_data.get('email', ''),
            "telefono": patient_data.get('telefono', ''),
            "direccion": patient_data.get('direccion', ''),
            "fecha_nacimiento": patient_data.get('fecha_nacimiento'),
            "genero": patient_data.get('genero', ''),
            "foto_perfil": patient_data.get('foto_perfil', ''),
            "avatar_url": user_data.get('avatar_url', ''),
            "fecha_ingreso": patient_data.get('fecha_ingreso'),
            "estado": patient_data.get('estado', ''),
            "notas": patient_data.get('notas', ''),
            "terapeuta_asignado": terapeuta_asignado,
            "proxima_sesion": proxima_sesion,
            "sesiones_completadas": sesiones_completadas,
            "ultima_sesion": ultima_sesion
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail="Failed to retrieve patient profile")

@router.put("/perfil")
async def update_patient_profile(
    profile_data: dict,
    current_user: dict = Depends(get_current_user),
    supabase: Client = Depends(get_supabase_client)
):
    """Update patient profile information"""
    # Check for both 'paciente' and 'patient' roles (in case of different naming)
    if current_user.get('role') not in ['paciente', 'patient']:
        raise HTTPException(status_code=403, detail="Access denied - Only patients can update their profile")
    
    try:
        # Only allow updating specific fields in paciente table
        update_data = {}
        if 'telefono' in profile_data:
            update_data['telefono'] = profile_data['telefono']
        if 'direccion' in profile_data:
            update_data['direccion'] = profile_data['direccion']
        if 'fecha_nacimiento' in profile_data:
            update_data['fecha_nacimiento'] = profile_data['fecha_nacimiento']
        if 'foto_perfil' in profile_data:
            update_data['foto_perfil'] = profile_data['foto_perfil']
        
        if not update_data:
            raise HTTPException(status_code=400, detail="No valid fields to update")
        
        # Update paciente table using user_id
        response = supabase.table("paciente").update(update_data).eq("user_id", current_user['id']).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Patient profile not found")
        
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=500, detail="Failed to update profile")

def generate_secure_password(length: int = 12) -> str:
    """Generate a secure temporary password"""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    password = ''.join(secrets.choice(alphabet) for _ in range(length))
    return password

def hash_password(password: str) -> str:
    """Hash a password using bcrypt"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def derive_service_types_from_sessions(supabase: Client, paciente_id: int) -> str:
    """Derive service types based on patient's session history"""
    try:
        # Get all sessions for this patient with session type info
        sessions_response = supabase.table("sesion").select(
            "tipo_sesion_id, tipo_sesion(nombre)"
        ).eq("paciente_id", paciente_id).execute()
        
        if not sessions_response.data:
            return None  # No sessions, no service type
        
        # Extract unique session type names
        session_types = set()
        for session in sessions_response.data:
            if session.get('tipo_sesion') and session['tipo_sesion'].get('nombre'):
                session_types.add(session['tipo_sesion']['nombre'])
        
        # Determine service type based on session types
        has_psicoterapia = 'psicoterapia' in session_types
        has_psicodelica = 'psicodelica' in session_types
        
        if has_psicoterapia and has_psicodelica:
            return 'ambos'
        elif has_psicoterapia:
            return 'psicoterapia'
        elif has_psicodelica:
            return 'psicodelicos'
        else:
            return None
            
    except Exception as e:
        print(f"Error deriving service types for patient {paciente_id}: {e}")
        return None

@router.post("/", response_model=PatientCreationResponse)
async def create_paciente(
    patient_data: UnifiedPatientCreate, 
    supabase: Client = Depends(get_supabase_client), 
    current_user: dict = Depends(get_current_user)
):
    """Create a patient with both user account and patient record"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can create patients."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Check if email already exists
        existing_user = supabase.table("users").select("id").eq("email", patient_data.email).execute()
        if existing_user.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"A user with email {patient_data.email} already exists."
            )

        # Generate secure temporary password
        temporary_password = generate_secure_password()
        
        # Hash the password before storing in database
        hashed_password = hash_password(temporary_password)
        
        # Create user account for patient (authentication only)
        user_data = {
            "email": patient_data.email,
            "name": f"{patient_data.nombre} {patient_data.apellido}",
            "role": "paciente",
            "contrasenia": hashed_password,  # Store hashed password securely
            "google_id": None,
            "must_change_password": True  # Force password change on first login for manually created patients
        }
        
        user_response = supabase.table("users").insert(user_data).execute()
        if not user_response.data or len(user_response.data) == 0:
            raise HTTPException(status_code=500, detail="Failed to create user account for patient.")
        
        created_user = user_response.data[0]
        
        # Clean up data - convert empty strings to None for optional fields
        def clean_field(value):
            if isinstance(value, str) and value.strip() == "":
                return None
            return value

        # Create patient record with all personal information
        patient_record_data = {
            "user_id": created_user['id'],
            "email": patient_data.email,  # Store email in paciente table too
            "nombre": patient_data.nombre,
            "apellido": patient_data.apellido,
            "edad": patient_data.edad,
            "estado_civil": clean_field(patient_data.estado_civil),
            "profesion_ocupacion": clean_field(patient_data.profesion_ocupacion),
            "nivel_escolaridad": clean_field(patient_data.nivel_escolaridad),
            "ha_hecho_terapia": patient_data.ha_hecho_terapia,
            "ha_hecho_psicodelicos": patient_data.ha_hecho_psicodelicos,
            "ha_hecho_constelaciones": patient_data.ha_hecho_constelaciones,
            "propuesta_terapia": clean_field(patient_data.propuesta_terapia),
            "tipo_servicio": patient_data.tipo_servicio,
            "telefono": patient_data.telefono,
            "whatsapp_mensajeria_consentimiento": bool(patient_data.whatsapp_mensajeria_consentimiento) if patient_data.whatsapp_mensajeria_consentimiento is not None else False,
            "fecha_nacimiento": clean_field(patient_data.fecha_nacimiento),
            "fecha_ingreso": patient_data.fecha_ingreso or datetime.now().date().isoformat(),
            "estado_terapia": patient_data.estado_terapia,
            "notas_terapeuticas": clean_field(patient_data.notas_terapeuticas),
            "objetivos_terapia": clean_field(patient_data.objetivos_terapia),
            "plan_tratamiento": clean_field(patient_data.plan_tratamiento),
            "total_sesiones": 0,
            "total_tiempo_minutos": 0,
            "ultima_sesion": None,
            "proxima_cita": None
        }
        
        patient_response = supabase.table("paciente").insert(patient_record_data).execute()
        if not patient_response.data or len(patient_response.data) == 0:
            # Rollback: delete the created user
            supabase.table("users").delete().eq("id", created_user['id']).execute()
            raise HTTPException(status_code=500, detail="Failed to create patient record.")
        
        created_patient = patient_response.data[0]
        
        # Create therapist-patient relationship
        relation_data = {"user_id": terapeuta_id, "paciente_id": created_patient['id']}
        relation_response = supabase.table("users_paciente").insert(relation_data).execute()
        
        if not relation_response.data or len(relation_response.data) == 0:
            # Rollback: delete both user and patient records
            supabase.table("paciente").delete().eq("id", created_patient['id']).execute()
            supabase.table("users").delete().eq("id", created_user['id']).execute()
            raise HTTPException(status_code=500, detail="Failed to link patient to therapist.")
        
        # Send WhatsApp first message if consent is given and phone number exists
        if created_patient.get('whatsapp_mensajeria_consentimiento') and patient_data.telefono:
            try:
                whatsapp_service.send_first_message_template(patient_data.telefono)
            except Exception as e:
                print(f"Warning: Failed to send WhatsApp first message to {patient_data.telefono}: {e}")
                # Don't fail patient creation if WhatsApp message fails
        
        return PatientCreationResponse(
            patient_id=created_patient['id'],
            user_id=created_user['id'],
            email=patient_data.email,
            temporary_password=temporary_password,  # Return plain text password for display (hashed version is stored in DB)
            message="Patient created successfully! Please share these login credentials with the patient."
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[UnifiedPatientDisplay])
async def read_pacientes(
    skip: int = 0, 
    limit: int = 100, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get unified patient data combining users and paciente tables"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can view the patient list."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Fetch paciente_ids associated with the therapist from users_paciente table
        user_paciente_response = supabase.table("users_paciente").select("paciente_id").eq("user_id", terapeuta_id).execute()
        
        if not user_paciente_response.data:
            return [] # No patients found for this therapist

        paciente_ids = [item['paciente_id'] for item in user_paciente_response.data]
        
        if not paciente_ids:
            return []

        # Fetch patient records with user data via JOIN
        # Using RPC or manual join since Supabase doesn't support complex joins directly
        patients_response = supabase.table("paciente").select("*").in_("id", paciente_ids).order("fecha_creacion", desc=True).range(skip, skip + limit - 1).execute()
        
        unified_patients = []
        for patient_record in patients_response.data:
            # Fetch corresponding user data
            user_response = supabase.table("users").select("*").eq("id", patient_record['user_id']).single().execute()
            
            if user_response.data:
                user_data = user_response.data
                
                # Derive service type from sessions
                tipo_servicio = derive_service_types_from_sessions(supabase, patient_record['id'])
                
                # Combine data
                unified_patient = UnifiedPatientDisplay(
                    # Patient record info
                    id=patient_record['id'],
                    fecha_creacion=patient_record['fecha_creacion'],
                    
                    # User info
                    user_id=user_data['id'],
                    email=user_data['email'],
                    
                    # Personal information from paciente table
                    nombre=patient_record.get('nombre', ''),
                    apellido=patient_record.get('apellido', ''),
                    edad=patient_record.get('edad'),
                    estado_civil=patient_record.get('estado_civil'),
                    profesion_ocupacion=patient_record.get('profesion_ocupacion'),
                    nivel_escolaridad=patient_record.get('nivel_escolaridad'),
                    ha_hecho_terapia=patient_record.get('ha_hecho_terapia'),
                    ha_hecho_psicodelicos=patient_record.get('ha_hecho_psicodelicos'),
                    ha_hecho_constelaciones=patient_record.get('ha_hecho_constelaciones'),
                    propuesta_terapia=patient_record.get('propuesta_terapia'),
                    tipo_servicio=tipo_servicio,
                    telefono_paciente=None,  # Not used in current schema
                    
                    # Personal information from paciente table
                    telefono=patient_record.get('telefono'),
                    whatsapp_mensajeria_consentimiento=patient_record.get('whatsapp_mensajeria_consentimiento'),
                    fecha_nacimiento=patient_record.get('fecha_nacimiento'),
                    
                    # Therapy-specific information from paciente table
                    fecha_ingreso=patient_record.get('fecha_ingreso'),
                    estado_terapia=patient_record.get('estado_terapia'),
                    notas_terapeuticas=patient_record.get('notas_terapeuticas'),
                    objetivos_terapia=patient_record.get('objetivos_terapia'),
                    plan_tratamiento=patient_record.get('plan_tratamiento'),
                    total_sesiones=patient_record.get('total_sesiones', 0),
                    total_tiempo_minutos=patient_record.get('total_tiempo_minutos', 0),
                    ultima_sesion=patient_record.get('ultima_sesion'),
                    proxima_cita=patient_record.get('proxima_cita')
                )
                
                unified_patients.append(unified_patient)
        
        return unified_patients
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An error occurred while fetching patients: {str(e)}")

@router.get("/unified/{paciente_id}", response_model=UnifiedPatientDisplay)
async def read_unified_patient(
    paciente_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get unified patient data combining users and paciente tables for a single patient"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted."
        )
    
    terapeuta_id_from_token = current_user.get('id')

    try:
        # Verify therapist has access to this patient via users_paciente table
        relation_response = supabase.table("users_paciente").select("user_id").eq("user_id", terapeuta_id_from_token).eq("paciente_id", paciente_id).execute()
        
        if not relation_response.data:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view this patient or patient not found."
            )
            
        # Fetch patient record
        patient_response = supabase.table("paciente").select("*").eq("id", paciente_id).single().execute()
        
        if not patient_response.data:
            raise HTTPException(status_code=404, detail="Patient not found")
            
        patient_record = patient_response.data
        
        # Fetch corresponding user data
        user_response = supabase.table("users").select("*").eq("id", patient_record['user_id']).single().execute()
        
        if not user_response.data:
            raise HTTPException(status_code=404, detail="User data not found for patient")
            
        user_data = user_response.data
        
        # Derive service type from sessions
        tipo_servicio = derive_service_types_from_sessions(supabase, patient_record['id'])
        
        # Combine data
        unified_patient = UnifiedPatientDisplay(
            # Patient record info
            id=patient_record['id'],
            fecha_creacion=patient_record['fecha_creacion'],
            
            # User info
            user_id=user_data['id'],
            email=user_data['email'],
            
            # Personal information from paciente table
            nombre=patient_record.get('nombre', ''),
            apellido=patient_record.get('apellido', ''),
            edad=patient_record.get('edad'),
            estado_civil=patient_record.get('estado_civil'),
            profesion_ocupacion=patient_record.get('profesion_ocupacion'),
            nivel_escolaridad=patient_record.get('nivel_escolaridad'),
            ha_hecho_terapia=patient_record.get('ha_hecho_terapia'),
            ha_hecho_psicodelicos=patient_record.get('ha_hecho_psicodelicos'),
            ha_hecho_constelaciones=patient_record.get('ha_hecho_constelaciones'),
            propuesta_terapia=patient_record.get('propuesta_terapia'),
            tipo_servicio=tipo_servicio,
            telefono_paciente=None,  # Not used in current schema
            
            # Personal information from paciente table
            telefono=patient_record.get('telefono'),
            whatsapp_mensajeria_consentimiento=patient_record.get('whatsapp_mensajeria_consentimiento'),
            fecha_nacimiento=patient_record.get('fecha_nacimiento'),
            
            # Therapy-specific information from paciente table
            fecha_ingreso=patient_record.get('fecha_ingreso'),
            estado_terapia=patient_record.get('estado_terapia'),
            notas_terapeuticas=patient_record.get('notas_terapeuticas'),
            objetivos_terapia=patient_record.get('objetivos_terapia'),
            plan_tratamiento=patient_record.get('plan_tratamiento'),
            total_sesiones=patient_record.get('total_sesiones', 0),
            total_tiempo_minutos=patient_record.get('total_tiempo_minutos', 0),
            ultima_sesion=patient_record.get('ultima_sesion'),
            proxima_cita=patient_record.get('proxima_cita')
        )
        
        return unified_patient
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{paciente_id}", response_model=Paciente)
async def read_paciente(
    paciente_id: str, # Changed to str to match previous usage, ensure your DB uses UUID for paciente.id if it's a string
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Legacy endpoint - kept for backward compatibility"""
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted."
        )
    
    terapeuta_id_from_token = current_user.get('id')

    try:
        # Verify therapist has access to this patient via users_paciente table
        relation_response = supabase.table("users_paciente").select("user_id").eq("user_id", terapeuta_id_from_token).eq("paciente_id", paciente_id).execute()
        
        if not relation_response.data:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view this patient or patient not found."
            )
            
        response = supabase.table("paciente").select("*").eq("id", paciente_id).single().execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Paciente not found")
            
        return response.data
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/{paciente_id}", response_model=Paciente)
async def update_paciente(
    paciente_id: str, # Changed to str
    paciente_update_data: PacienteCreate,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can update patients."
        )
    
    terapeuta_id_from_token = current_user.get('id')

    try:
        # Verify therapist has access to this patient
        relation_response = supabase.table("users_paciente").select("user_id").eq("user_id", terapeuta_id_from_token).eq("paciente_id", paciente_id).execute()
        
        if not relation_response.data:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to update this patient or patient not found."
            )
        
        # Ensure terapeuta_id is not in the update payload directly
        update_payload = paciente_update_data.model_dump(exclude_unset=True)
        update_payload.pop('terapeuta_id', None)


        response = supabase.table("paciente").update(update_payload).eq("id", paciente_id).execute()
        if not response.data or len(response.data) == 0:
            raise HTTPException(status_code=500, detail="Failed to update patient data.")
        return response.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/{paciente_id}")
async def delete_paciente(
    paciente_id: str, # Changed to str
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can delete patients."
        )
        
    terapeuta_id_from_token = current_user.get('id')

    try:
        # Verify therapist has access to this patient
        relation_response = supabase.table("users_paciente").select("user_id").eq("user_id", terapeuta_id_from_token).eq("paciente_id", paciente_id).execute()
        
        if not relation_response.data:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to delete this patient or patient not found."
            )

        # Get the patient record to find the associated user_id
        patient_response = supabase.table("paciente").select("user_id").eq("id", paciente_id).execute()
        
        if not patient_response.data:
            raise HTTPException(status_code=404, detail="Patient not found")
        
        patient_user_id = patient_response.data[0]["user_id"]

        # Delete related records in the correct order to avoid foreign key constraint violations
        
        # 1. Delete sessions for this patient (with S3 cleanup)
        try:
            # First, get all sessions with video URLs to clean up S3
            sessions_response = supabase.table("sesion").select("id, video_url").eq("paciente_id", paciente_id).execute()
            
            # Delete S3 videos for each session
            if sessions_response.data:
                from .aws_bucket import delete_s3_object_direct
                for session in sessions_response.data:
                    video_url = session.get('video_url')
                    if video_url and video_url.startswith('/aws-s3/files/'):
                        s3_file_key = video_url.replace('/aws-s3/files/', '')
                        try:
                            delete_s3_object_direct(s3_file_key, current_user["id"], current_user["role"])
                        except Exception:
                            pass  # Continue even if S3 deletion fails
            
            # Then delete sessions from DB
            supabase.table("sesion").delete().eq("paciente_id", paciente_id).execute()
        except Exception as e:
            pass
        # 2. Delete patient-exercise associations
        try:
            supabase.table("paciente_ejercicio").delete().eq("paciente_id", paciente_id).execute()
        except Exception:
            pass

        # 3. Delete patient-module associations
        try:
            supabase.table("paciente_modulo").delete().eq("paciente_id", paciente_id).execute()
        except Exception:
            pass

        # 4. Delete AI conversations for this patient
        try:
            supabase.table("conversacion_ia").delete().eq("paciente_id", paciente_id).execute()
        except Exception:
            pass

        # 4.5. Cancel any pending invitations for this patient's email/phone
        try:
            # Get patient email and phone to find related invitations
            patient_full = supabase.table("paciente").select("telefono").eq("id", paciente_id).execute()
            user_data = supabase.table("users").select("email").eq("id", patient_user_id).execute()
            
            if patient_full.data and user_data.data:
                patient_phone = patient_full.data[0].get("telefono")
                patient_email = user_data.data[0].get("email")
                
                # Cancel invitations by email
                if patient_email:
                    supabase.table("invitations").update({"status": "cancelled"}).eq("email", patient_email).eq("status", "pending").execute()
                
                # Cancel invitations by phone
                if patient_phone:
                    supabase.table("invitations").update({"status": "cancelled"}).eq("phone_number", patient_phone).eq("status", "pending").execute()
        except Exception:
            pass

        # 5. Delete the relationship in users_paciente
        users_paciente_response = supabase.table("users_paciente").delete().eq("paciente_id", paciente_id).execute()
        
        # 6. Delete the patient record
        paciente_response = supabase.table("paciente").delete().eq("id", paciente_id).execute()
        
        # 7. Delete the associated user account
        try:
            user_response = supabase.table("users").delete().eq("id", patient_user_id).execute()
        except Exception:
            # Don't fail the whole operation if user deletion fails
            pass

        return {"message": "Patient and associated data deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Patient Dashboard Models
class PatientDashboardData(BaseModel):
    # Patient personal information
    id: str
    nombre: str
    apellido: str
    email: str
    
    # Metrics
    total_sesiones: int
    total_tiempo_minutos: int
    ejercicios_asignados: int
    
    # Dates
    ultima_sesion: Optional[str] = None
    proxima_cita: Optional[str] = None
    fecha_ingreso: Optional[str] = None
    
    # Recent sessions preview (just basic info)
    sesiones_recientes: List[dict] = []

@router.get("/paciente/dashboard", response_model=PatientDashboardData)
async def get_patient_dashboard(
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get dashboard data for the current patient"""
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own dashboard."
        )
    
    try:
        # Get patient record from user ID
        patient_response = supabase.table("paciente").select("*").eq("user_id", current_user['id']).execute()
        if not patient_response.data:
            raise HTTPException(status_code=404, detail="Patient record not found")
        
        patient_data = patient_response.data[0]
        
        # Get user data for personal information
        user_response = supabase.table("users").select("name, email").eq("id", current_user['id']).execute()
        if not user_response.data:
            raise HTTPException(status_code=404, detail="User record not found")
        
        user_data = user_response.data[0]
        
        # Get assigned exercises count
        exercises_response = supabase.table("paciente_ejercicio").select("ejercicio_id").eq("paciente_id", patient_data['id']).execute()
        ejercicios_count = len(exercises_response.data) if exercises_response.data else 0
        
        # Get recent sessions (last 3)
        sessions_response = supabase.table("sesion").select("id, fecha, numero_sesion, duracion_minutos").eq("paciente_id", patient_data['id']).order("fecha", desc=True).limit(3).execute()
        
        recent_sessions = []
        if sessions_response.data:
            for session in sessions_response.data:
                recent_sessions.append({
                    "id": session.get('id'),
                    "fecha": session.get('fecha'),
                    "numero_sesion": session.get('numero_sesion'),
                    "duracion_minutos": session.get('duracion_minutos')
                })
        
        # Split name into first and last name
        name_parts = user_data['name'].split(' ', 1)
        nombre = name_parts[0] if name_parts else ""
        apellido = name_parts[1] if len(name_parts) > 1 else ""
        
        return PatientDashboardData(
            id=patient_data['id'],
            nombre=nombre,
            apellido=apellido,
            email=user_data['email'],
            total_sesiones=patient_data.get('total_sesiones', 0),
            total_tiempo_minutos=patient_data.get('total_tiempo_minutos', 0),
            ejercicios_asignados=ejercicios_count,
            ultima_sesion=patient_data.get('ultima_sesion'),
            proxima_cita=patient_data.get('proxima_cita'),
            fecha_ingreso=patient_data.get('fecha_ingreso'),
            sesiones_recientes=recent_sessions
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving dashboard data: {str(e)}")