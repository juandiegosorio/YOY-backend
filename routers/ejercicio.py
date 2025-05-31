from fastapi import APIRouter, HTTPException, Depends, status
from typing import List
from database import get_supabase_client
from models import Ejercicio, EjercicioCreate
from supabase import Client
from routers.auth import get_current_user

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
        # Filter by both id and terapeuta_id for security
        response = supabase.table("ejercicio").delete().eq("id", ejercicio_id).eq("terapeuta_id", terapeuta_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        return {"message": "Ejercicio deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 