from fastapi import APIRouter, HTTPException, Depends
from typing import List
from database import get_supabase_client
from models import Modulo, ModuloCreate
from supabase import Client

router = APIRouter(
    prefix="/modulos",
    tags=["modulos"]
)

@router.post("/", response_model=Modulo)
async def create_modulo(modulo: ModuloCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo").insert(modulo.model_dump()).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[Modulo])
async def read_modulos(skip: int = 0, limit: int = 100, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo").select("*").range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{modulo_id}", response_model=Modulo)
async def read_modulo(modulo_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo").select("*").eq("id", modulo_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Módulo not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{modulo_id}", response_model=Modulo)
async def update_modulo(modulo_id: int, modulo: ModuloCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo").update(modulo.model_dump()).eq("id", modulo_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Módulo not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{modulo_id}")
async def delete_modulo(modulo_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo").delete().eq("id", modulo_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Módulo not found")
        return {"message": "Módulo deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 