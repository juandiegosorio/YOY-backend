from fastapi import APIRouter, HTTPException, Depends
from typing import List
from shared.config.database import get_supabase_client
from shared.models.base import ModuloEjercicio, ModuloEjercicioCreate
from supabase import Client

router = APIRouter(
    prefix="/modulo-ejercicios",
    tags=["modulo-ejercicios"]
)

@router.post("/", response_model=ModuloEjercicio)
async def create_modulo_ejercicio(modulo_ejercicio: ModuloEjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if the relationship already exists
        response = supabase.table("modulo_ejercicio").select("*").eq("modulo_id", modulo_ejercicio.modulo_id).eq("ejercicio_id", modulo_ejercicio.ejercicio_id).execute()
        if response.data:
            raise HTTPException(status_code=400, detail="This exercise is already assigned to this module")

        # Check if modulo exists
        modulo = supabase.table("modulo").select("id").eq("id", modulo_ejercicio.modulo_id).execute()
        if not modulo.data:
            raise HTTPException(status_code=404, detail="Module not found")

        # Check if ejercicio exists
        ejercicio = supabase.table("ejercicio").select("id").eq("id", modulo_ejercicio.ejercicio_id).execute()
        if not ejercicio.data:
            raise HTTPException(status_code=404, detail="Exercise not found")

        response = supabase.table("modulo_ejercicio").insert(modulo_ejercicio.model_dump()).execute()
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[ModuloEjercicio])
async def read_modulo_ejercicios(skip: int = 0, limit: int = 100, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo_ejercicio").select("*").range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/modulo/{modulo_id}", response_model=List[ModuloEjercicio])
async def read_modulo_ejercicios_by_modulo(modulo_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if modulo exists
        modulo = supabase.table("modulo").select("id").eq("id", modulo_id).execute()
        if not modulo.data:
            raise HTTPException(status_code=404, detail="Module not found")

        response = supabase.table("modulo_ejercicio").select("*").eq("modulo_id", modulo_id).order("orden").execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/ejercicio/{ejercicio_id}", response_model=List[ModuloEjercicio])
async def read_modulo_ejercicios_by_ejercicio(ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if ejercicio exists
        ejercicio = supabase.table("ejercicio").select("id").eq("id", ejercicio_id).execute()
        if not ejercicio.data:
            raise HTTPException(status_code=404, detail="Exercise not found")

        response = supabase.table("modulo_ejercicio").select("*").eq("ejercicio_id", ejercicio_id).execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/modulo/{modulo_id}/ejercicio/{ejercicio_id}", response_model=ModuloEjercicio)
async def update_modulo_ejercicio(modulo_id: int, ejercicio_id: int, modulo_ejercicio: ModuloEjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo_ejercicio").update(modulo_ejercicio.model_dump()).eq("modulo_id", modulo_id).eq("ejercicio_id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Module-Exercise relationship not found")
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/modulo/{modulo_id}/ejercicio/{ejercicio_id}")
async def delete_modulo_ejercicio(modulo_id: int, ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("modulo_ejercicio").delete().eq("modulo_id", modulo_id).eq("ejercicio_id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Module-Exercise relationship not found")
        return {"message": "Module-Exercise relationship deleted successfully"}
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 