from fastapi import APIRouter, HTTPException, Depends
from typing import List
from shared.config.database import get_supabase_client
from shared.models.base import PacienteModulo, PacienteModuloCreate
from supabase import Client

router = APIRouter(
    prefix="/paciente-modulos",
    tags=["paciente-modulos"]
)

@router.post("/", response_model=PacienteModulo)
async def create_paciente_modulo(paciente_modulo: PacienteModuloCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if the relationship already exists
        response = supabase.table("paciente_modulo").select("*").eq("paciente_id", paciente_modulo.paciente_id).eq("modulo_id", paciente_modulo.modulo_id).execute()
        if response.data:
            raise HTTPException(status_code=400, detail="This module is already assigned to this patient")

        # Check if paciente exists
        paciente = supabase.table("paciente").select("id").eq("id", paciente_modulo.paciente_id).execute()
        if not paciente.data:
            raise HTTPException(status_code=404, detail="Patient not found")

        # Check if modulo exists
        modulo = supabase.table("modulo").select("id").eq("id", paciente_modulo.modulo_id).execute()
        if not modulo.data:
            raise HTTPException(status_code=404, detail="Module not found")

        response = supabase.table("paciente_modulo").insert(paciente_modulo.model_dump()).execute()
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[PacienteModulo])
async def read_paciente_modulos(skip: int = 0, limit: int = 100, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_modulo").select("*").range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/paciente/{paciente_id}", response_model=List[PacienteModulo])
async def read_paciente_modulos_by_paciente(paciente_id: str, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if paciente exists
        paciente = supabase.table("paciente").select("id").eq("id", paciente_id).execute()
        if not paciente.data:
            raise HTTPException(status_code=404, detail="Patient not found")

        response = supabase.table("paciente_modulo").select("*").eq("paciente_id", paciente_id).execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/modulo/{modulo_id}", response_model=List[PacienteModulo])
async def read_paciente_modulos_by_modulo(modulo_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if modulo exists
        modulo = supabase.table("modulo").select("id").eq("id", modulo_id).execute()
        if not modulo.data:
            raise HTTPException(status_code=404, detail="Module not found")

        response = supabase.table("paciente_modulo").select("*").eq("modulo_id", modulo_id).execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{id}", response_model=PacienteModulo)
async def update_paciente_modulo(id: int, paciente_modulo: PacienteModuloCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_modulo").update(paciente_modulo.model_dump()).eq("id", id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="PacienteModulo not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/paciente/{paciente_id}/modulo/{modulo_id}")
async def delete_paciente_modulo(paciente_id: str, modulo_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_modulo").delete().eq("paciente_id", paciente_id).eq("modulo_id", modulo_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Patient-Module relationship not found")
        return {"message": "Patient-Module relationship deleted successfully"}
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 