from fastapi import APIRouter, HTTPException, Depends, status
from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel
from shared.config.database import get_supabase_client
from shared.models.base import Ejercicio, EjercicioCreate
from supabase import Client
from app.api.v1.auth import get_current_user

router = APIRouter(
    prefix="/ejercicios",
    tags=["ejercicios"]
)

@router.post("/", response_model=Ejercicio)
async def create_ejercicio(
    ejercicio: EjercicioCreate, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can create exercises."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Set terapeuta_id automatically
        ejercicio_data = ejercicio.model_dump()
        ejercicio_data['terapeuta_id'] = terapeuta_id
        
        response = supabase.table("ejercicio").insert(ejercicio_data).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[Ejercicio])
async def read_ejercicios(
    skip: int = 0, 
    limit: int = 100, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can view exercises."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Filter exercises by terapeuta_id
        response = supabase.table("ejercicio").select("*").eq("terapeuta_id", terapeuta_id).range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Patient Exercise Models
class PatientExerciseDetail(BaseModel):
    id: int
    titulo: str
    descripcion: Optional[str] = None
    categoria: Optional[str] = None
    archivo_url: Optional[List[str]] = None  # Changed to List[str] for multiple files
    fecha_creacion: datetime
    asignado_en: datetime
    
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

# Patient-specific exercise endpoints (MUST be before generic /{ejercicio_id} route)
@router.get("/paciente/mis-ejercicios", response_model=List[PatientExerciseDetail])
async def get_patient_exercises(
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get all exercises assigned to the current patient"""
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own exercises."
        )
    
    try:
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Get exercise-patient assignments
        assignments = supabase.table("paciente_ejercicio").select("ejercicio_id, asignado_en").eq("paciente_id", patient_id).execute()
        
        exercises = []
        if assignments.data:
            for assignment in assignments.data:
                # Get exercise details
                exercise_response = supabase.table("ejercicio").select("*").eq("id", assignment['ejercicio_id']).execute()
                if exercise_response.data:
                    exercise = exercise_response.data[0]
                    exercises.append(PatientExerciseDetail(
                        id=exercise['id'],
                        titulo=exercise['titulo'],
                        descripcion=exercise.get('descripcion'),
                        categoria=exercise.get('categoria'),
                        archivo_url=exercise.get('archivo_url'),
                        fecha_creacion=exercise['fecha_creacion'],
                        asignado_en=assignment['asignado_en']
                    ))
        
        return exercises
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving patient exercises: {str(e)}")

@router.get("/paciente/ejercicio/{ejercicio_id}", response_model=PatientExerciseDetail)
async def get_patient_exercise_detail(
    ejercicio_id: int,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get detailed information for a specific exercise - only if assigned to current patient"""
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own exercises."
        )
    
    try:
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Check if exercise is assigned to this patient
        assignment = supabase.table("paciente_ejercicio").select("asignado_en").eq("paciente_id", patient_id).eq("ejercicio_id", ejercicio_id).execute()
        
        if not assignment.data:
            raise HTTPException(status_code=404, detail="Exercise not found or not assigned to you")
        
        # Get exercise details
        exercise_response = supabase.table("ejercicio").select("*").eq("id", ejercicio_id).execute()
        
        if not exercise_response.data:
            raise HTTPException(status_code=404, detail="Exercise not found")
            
        exercise = exercise_response.data[0]
        
        return PatientExerciseDetail(
            id=exercise['id'],
            titulo=exercise['titulo'],
            descripcion=exercise.get('descripcion'),
            categoria=exercise.get('categoria'),
            archivo_url=exercise.get('archivo_url'),
            fecha_creacion=exercise['fecha_creacion'],
            asignado_en=assignment.data[0]['asignado_en']
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving exercise details: {str(e)}")

@router.get("/{ejercicio_id}", response_model=Ejercicio)
async def read_ejercicio(
    ejercicio_id: int, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can view exercises."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Filter by both id and terapeuta_id for security
        response = supabase.table("ejercicio").select("*").eq("id", ejercicio_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{ejercicio_id}", response_model=Ejercicio)
async def update_ejercicio(
    ejercicio_id: int, 
    ejercicio: EjercicioCreate, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can update exercises."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # Ensure terapeuta_id is not changed and filter by terapeuta_id
        ejercicio_data = ejercicio.model_dump()
        ejercicio_data['terapeuta_id'] = terapeuta_id  # Ensure it stays with the same therapist
        
        response = supabase.table("ejercicio").update(ejercicio_data).eq("id", ejercicio_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{ejercicio_id}")
async def delete_ejercicio(
    ejercicio_id: int, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only therapists can delete exercises."
        )
    
    terapeuta_id = current_user.get('id')
    if not terapeuta_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Therapist ID not found in token."
        )

    try:
        # First get the exercise to find its files
        exercise_response = supabase.table("ejercicio").select("archivo_url").eq("id", ejercicio_id).eq("terapeuta_id", terapeuta_id).execute()
        if not exercise_response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        
        exercise = exercise_response.data[0]
        archivo_urls = exercise.get('archivo_url', [])
        
        # Delete files from S3 if they exist
        if archivo_urls:
            from app.api.v1.aws_bucket import delete_s3_object_direct
            from urllib.parse import unquote
            for url in archivo_urls:
                if url and url.startswith('/aws-s3/files/'):
                    # Extract file key from URL (no longer URL-encoded)
                    file_key = url.replace('/aws-s3/files/', '')
                    try:
                        delete_s3_object_direct(file_key, terapeuta_id, "terapeuta")
                    except Exception as e:
                        # Log error but don't fail the deletion
                        pass
        
        # Delete the exercise from database
        response = supabase.table("ejercicio").delete().eq("id", ejercicio_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        
        return {"message": "Ejercicio deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

 