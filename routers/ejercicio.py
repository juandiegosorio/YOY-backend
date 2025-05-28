from fastapi import APIRouter, HTTPException, Depends
from typing import List
from database import get_supabase_client
from models import Ejercicio, EjercicioCreate
from supabase import Client

router = APIRouter(
    prefix="/ejercicios",
    tags=["ejercicios"]
)

@router.post("/", response_model=Ejercicio)
async def create_ejercicio(ejercicio: EjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("ejercicio").insert(ejercicio.model_dump()).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[Ejercicio])
async def read_ejercicios(skip: int = 0, limit: int = 100, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("ejercicio").select("*").range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{ejercicio_id}", response_model=Ejercicio)
async def read_ejercicio(ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("ejercicio").select("*").eq("id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{ejercicio_id}", response_model=Ejercicio)
async def update_ejercicio(ejercicio_id: int, ejercicio: EjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("ejercicio").update(ejercicio.model_dump()).eq("id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{ejercicio_id}")
async def delete_ejercicio(ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("ejercicio").delete().eq("id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Ejercicio not found")
        return {"message": "Ejercicio deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 