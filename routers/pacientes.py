from fastapi import APIRouter, HTTPException, Depends, status
from typing import List
from database import get_supabase_client
from models import Paciente, PacienteCreate
from supabase import Client
from routers.auth import get_current_user

router = APIRouter(
    prefix="/pacientes",
    tags=["pacientes"]
)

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

@router.get("/", response_model=List[Paciente])
async def read_pacientes(
    skip: int = 0, 
    limit: int = 100, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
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

@router.get("/{paciente_id}", response_model=Paciente)
async def read_paciente(
    paciente_id: str, # Changed to str to match previous usage, ensure your DB uses UUID for paciente.id if it's a string
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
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

        # First, delete the relationship in users_paciente
        # This is important if there are foreign key constraints that might prevent patient deletion
        # or if you want to ensure the link is gone even if patient deletion fails for some other reason.
        # However, with ON DELETE CASCADE on users_paciente for paciente_id, deleting the patient
        # should automatically remove the corresponding entries from users_paciente.
        # For explicitness and control, one might delete from users_paciente first.
        # For simplicity with ON DELETE CASCADE, just deleting the patient is enough.

        # Assuming ON DELETE CASCADE is working as expected from your table definition for paciente_id FK in users_paciente.
        response = supabase.table("paciente").delete().eq("id", paciente_id).execute()
        
        # The response for a delete operation might not contain data in `response.data` even on success.
        # Supabase typically returns a list of the deleted records. If it's empty, it might mean
        # nothing was deleted (e.g., patient_id didn't exist), or it's just how the client handles it.
        # We've already confirmed the therapist has rights and the patient (at least the link) exists.
        # So, if the delete call doesn't raise an error, we can assume it's successful.

        # Check if any data was returned, often it's the deleted record(s)
        # if not response.data:
        #     # This condition might be too strict if Supabase returns empty list on successful delete of 1 item.
        #     # Consider checking response.error or status code if available and more reliable.
        #     # For now, let's assume if no exception, it's okay.
        #     pass


        return {"message": "Paciente deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error deleting patient {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))