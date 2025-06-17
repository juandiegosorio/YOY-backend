from fastapi import APIRouter, HTTPException, Depends, status
from typing import List, Optional
from pydantic import BaseModel
from database import get_supabase_client
from models import Paciente, PacienteCreate, UnifiedPatientCreate, PatientCreationResponse, UnifiedPatientDisplay
from supabase import Client
from routers.auth import get_current_user
import secrets
import string
import bcrypt
from datetime import datetime

router = APIRouter(
    prefix="/pacientes",
    tags=["pacientes"]
)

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
        # Get all sessions for this patient
        sessions_response = supabase.table("sesion").select("tipo_sesion").eq("paciente_id", paciente_id).execute()
        
        if not sessions_response.data:
            return None  # No sessions, no service type
        
        # Extract unique session types
        session_types = set(session['tipo_sesion'] for session in sessions_response.data)
        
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

@router.post("/unified", response_model=PatientCreationResponse)
async def create_unified_patient(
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
            "google_id": None
        }
        
        user_response = supabase.table("users").insert(user_data).execute()
        if not user_response.data or len(user_response.data) == 0:
            raise HTTPException(status_code=500, detail="Failed to create user account for patient.")
        
        created_user = user_response.data[0]
        
        # Create patient record with all personal information
        patient_record_data = {
            "user_id": created_user['id'],
            "nombre": patient_data.nombre,
            "apellido": patient_data.apellido,
            "edad": patient_data.edad,
            "estado_civil": patient_data.estado_civil,
            "profesion_ocupacion": patient_data.profesion_ocupacion,
            "nivel_escolaridad": patient_data.nivel_escolaridad,
            "ha_hecho_terapia": patient_data.ha_hecho_terapia,
            "ha_hecho_psicodelicos": patient_data.ha_hecho_psicodelicos,
            "ha_hecho_constelaciones": patient_data.ha_hecho_constelaciones,
            "propuesta_terapia": patient_data.propuesta_terapia,
            "tipo_servicio": patient_data.tipo_servicio,
            "fecha_ingreso": patient_data.fecha_ingreso or datetime.now().date().isoformat(),
            "estado_terapia": patient_data.estado_terapia,
            "notas_terapeuticas": patient_data.notas_terapeuticas,
            "objetivos_terapia": patient_data.objetivos_terapia,
            "plan_tratamiento": patient_data.plan_tratamiento,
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
        print(f"Error creating unified patient: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/", response_model=Paciente)
async def create_paciente(paciente: PacienteCreate, supabase: Client = Depends(get_supabase_client), current_user: dict = Depends(get_current_user)):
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
        # Create patient
        patient_data_to_insert = paciente.model_dump()
        # Remove terapeuta_id from patient_data_to_insert if present, as it's not a direct column anymore
        patient_data_to_insert.pop('terapeuta_id', None) 
        # Remove tipo_servicio as it will be derived from sessions
        patient_data_to_insert.pop('tipo_servicio', None)
        
        response = supabase.table("paciente").insert(patient_data_to_insert).execute()
        if not response.data or len(response.data) == 0:
            raise HTTPException(status_code=500, detail="Failed to create patient in database.")
        
        created_patient = response.data[0]
        
        # Create relationship in users_paciente table
        relation_data = {"user_id": terapeuta_id, "paciente_id": created_patient['id']}
        relation_response = supabase.table("users_paciente").insert(relation_data).execute()
        
        if not relation_response.data or len(relation_response.data) == 0:
            # Optionally, delete the created patient if relation fails
            supabase.table("paciente").delete().eq("id", created_patient['id']).execute()
            raise HTTPException(status_code=500, detail="Failed to link patient to therapist.")
            
        # Set derived service type (will be None for new patients)
        created_patient['tipo_servicio'] = derive_service_types_from_sessions(supabase, created_patient['id'])
        
        return created_patient
    except Exception as e:
        print(f"Error creating patient: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/unified", response_model=List[UnifiedPatientDisplay])
async def read_unified_patients(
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
        print(f"Error reading unified patients: {e}")
        raise HTTPException(status_code=500, detail=f"An error occurred while fetching patients: {str(e)}")

@router.get("/", response_model=List[Paciente])
async def read_pacientes(
    skip: int = 0, 
    limit: int = 100, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Legacy endpoint - kept for backward compatibility"""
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

        # Fetch patient details for the retrieved paciente_ids
        response = supabase.table("paciente").select("*").in_("id", paciente_ids).order("fecha_creacion", desc=True).range(skip, skip + limit - 1).execute()
        
        # Add derived service types for each patient
        patients = response.data
        for patient in patients:
            patient['tipo_servicio'] = derive_service_types_from_sessions(supabase, patient['id'])
        
        return patients
    except Exception as e:
        print(f"Error reading patients: {e}")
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
        print(f"Error reading unified patient {paciente_id}: {e}")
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
        print(f"Error reading patient {paciente_id}: {e}")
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
        print(f"Error updating patient {paciente_id}: {e}")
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
        
        # 1. Delete sessions for this patient
        try:
            supabase.table("sesion").delete().eq("paciente_id", paciente_id).execute()
        except Exception as e:
            print(f"Warning: Error deleting sessions for patient {paciente_id}: {e}")
        
        # 2. Delete patient-exercise associations
        try:
            supabase.table("paciente_ejercicio").delete().eq("paciente_id", paciente_id).execute()
        except Exception as e:
            print(f"Warning: Error deleting patient-exercise associations for patient {paciente_id}: {e}")
        
        # 3. Delete patient-module associations
        try:
            supabase.table("paciente_modulo").delete().eq("paciente_id", paciente_id).execute()
        except Exception as e:
            print(f"Warning: Error deleting patient-module associations for patient {paciente_id}: {e}")
        
        # 4. Delete AI conversations for this patient
        try:
            supabase.table("conversacion_ia").delete().eq("paciente_id", paciente_id).execute()
        except Exception as e:
            print(f"Warning: Error deleting AI conversations for patient {paciente_id}: {e}")
        
        # 5. Delete the relationship in users_paciente
        users_paciente_response = supabase.table("users_paciente").delete().eq("paciente_id", paciente_id).execute()
        
        # 6. Delete the patient record
        paciente_response = supabase.table("paciente").delete().eq("id", paciente_id).execute()
        
        # 7. Delete the associated user account
        try:
            user_response = supabase.table("users").delete().eq("id", patient_user_id).execute()
        except Exception as e:
            print(f"Warning: Error deleting user account {patient_user_id}: {e}")
            # Don't fail the whole operation if user deletion fails
        
        return {"message": "Patient and associated data deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error deleting patient {paciente_id}: {e}")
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
        print(f"Error getting patient dashboard data: {e}")
        raise HTTPException(status_code=500, detail=f"Error retrieving dashboard data: {str(e)}")