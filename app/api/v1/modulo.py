from fastapi import APIRouter, HTTPException, Depends, status
from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel
from shared.config.database import get_supabase_client
from shared.models.base import Modulo, ModuloCreate
from supabase import Client
from app.api.v1.auth import get_current_user

router = APIRouter(
    prefix="/modulos",
    tags=["modulos"]
)

@router.post("/", response_model=Modulo)
async def create_modulo(
    modulo: ModuloCreate, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can create modules."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Set terapeuta_id automatically
        modulo_data = modulo.model_dump()
        modulo_data['terapeuta_id'] = terapeuta_id
        
        response = supabase.table("modulo").insert(modulo_data).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[Modulo])
async def read_modulos(
    skip: int = 0, 
    limit: int = 100, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can view modules."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Filter modules by terapeuta_id
        response = supabase.table("modulo").select("*").eq("terapeuta_id", terapeuta_id).range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Patient Module Models
class PatientModuleDetail(BaseModel):
    id: int
    titulo: str
    descripcion: Optional[str] = None
    fecha_creacion: datetime
    asignado_en: datetime
    ejercicios_count: int = 0
    
    class Config:
        from_attributes = True

# Helper function to get patient ID from user ID
async def get_patient_id_from_user_id(user_id: str, supabase: Client) -> str:
    """Get patient ID from user ID"""
    try:
        result = supabase.table("paciente").select("id").eq("user_id", user_id).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="Patient record not found for this user")
        return result.data[0]['id']
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error finding patient record: {str(e)}")

# Patient-specific module endpoints (MUST be before generic /{modulo_id} route)
@router.get("/paciente/mis-modulos", response_model=List[PatientModuleDetail])
async def get_patient_modules(
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get all modules assigned to the current patient"""
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own modules."
        )
    
    try:
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Get module-patient assignments
        assignments = supabase.table("paciente_modulo").select("modulo_id, asignado_en").eq("paciente_id", patient_id).execute()
        
        modules = []
        if assignments.data:
            for assignment in assignments.data:
                # Get module details
                module_response = supabase.table("modulo").select("*").eq("id", assignment['modulo_id']).execute()
                if module_response.data:
                    module = module_response.data[0]
                    
                    # Get exercise count for this module
                    exercise_count_response = supabase.table("modulo_ejercicio").select("ejercicio_id").eq("modulo_id", module['id']).execute()
                    exercise_count = len(exercise_count_response.data) if exercise_count_response.data else 0
                    
                    modules.append(PatientModuleDetail(
                        id=module['id'],
                        titulo=module['titulo'],
                        descripcion=module.get('descripcion'),
                        fecha_creacion=module['fecha_creacion'],
                        asignado_en=assignment['asignado_en'],
                        ejercicios_count=exercise_count
                    ))
        
        return modules
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving patient modules: {str(e)}")

@router.get("/paciente/modulo/{modulo_id}", response_model=PatientModuleDetail)
async def get_patient_module_detail(
    modulo_id: int,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get detailed information for a specific module - only if assigned to current patient"""
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own modules."
        )
    
    try:
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Check if module is assigned to this patient
        assignment = supabase.table("paciente_modulo").select("asignado_en").eq("paciente_id", patient_id).eq("modulo_id", modulo_id).execute()
        
        if not assignment.data:
            raise HTTPException(status_code=404, detail="Module not found or not assigned to you")
        
        # Get module details
        module_response = supabase.table("modulo").select("*").eq("id", modulo_id).execute()
        
        if not module_response.data:
            raise HTTPException(status_code=404, detail="Module not found")
            
        module = module_response.data[0]
        
        # Get exercise count for this module
        exercise_count_response = supabase.table("modulo_ejercicio").select("ejercicio_id").eq("modulo_id", module['id']).execute()
        exercise_count = len(exercise_count_response.data) if exercise_count_response.data else 0
        
        return PatientModuleDetail(
            id=module['id'],
            titulo=module['titulo'],
            descripcion=module.get('descripcion'),
            fecha_creacion=module['fecha_creacion'],
            asignado_en=assignment.data[0]['asignado_en'],
            ejercicios_count=exercise_count
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving module details: {str(e)}")

@router.get("/{modulo_id}", response_model=Modulo)
async def read_modulo(
    modulo_id: int, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can view modules."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Filter by both id and terapeuta_id for security
        response = supabase.table("modulo").select("*").eq("id", modulo_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Módulo not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{modulo_id}", response_model=Modulo)
async def update_modulo(
    modulo_id: int, 
    modulo: ModuloCreate, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can update modules."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Ensure terapeuta_id is not changed and filter by terapeuta_id
        modulo_data = modulo.model_dump()
        modulo_data['terapeuta_id'] = terapeuta_id  # Ensure it stays with the same therapist
        
        response = supabase.table("modulo").update(modulo_data).eq("id", modulo_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Módulo not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{modulo_id}")
async def delete_modulo(
    modulo_id: int, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can delete modules."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Filter by both id and terapeuta_id for security
        response = supabase.table("modulo").delete().eq("id", modulo_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Módulo not found")
        return {"message": "Módulo deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

 