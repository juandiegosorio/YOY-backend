from fastapi import APIRouter, HTTPException, Depends, status
from typing import List
from database import get_supabase_client
from models import Modulo, ModuloCreate
from supabase import Client
from routers.auth import get_current_user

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