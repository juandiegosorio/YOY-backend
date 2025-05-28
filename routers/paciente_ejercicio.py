from fastapi import APIRouter, HTTPException, Depends
from typing import List
from database import get_supabase_client
from models import PacienteEjercicio, PacienteEjercicioCreate
from supabase import Client

router = APIRouter(
    prefix="/paciente-ejercicios",
    tags=["paciente-ejercicios"]
)

@router.post("/", response_model=PacienteEjercicio)
async def create_paciente_ejercicio(paciente_ejercicio: PacienteEjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if the relationship already exists
        response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_ejercicio.paciente_id).eq("ejercicio_id", paciente_ejercicio.ejercicio_id).execute()
        if response.data:
            raise HTTPException(status_code=400, detail="This exercise is already assigned to this patient")

        # Check if paciente exists
        paciente = supabase.table("paciente").select("id").eq("id", paciente_ejercicio.paciente_id).execute()
        if not paciente.data:
            raise HTTPException(status_code=404, detail="Patient not found")

        # Check if ejercicio exists
        ejercicio = supabase.table("ejercicio").select("id").eq("id", paciente_ejercicio.ejercicio_id).execute()
        if not ejercicio.data:
            raise HTTPException(status_code=404, detail="Exercise not found")

        response = supabase.table("paciente_ejercicio").insert(paciente_ejercicio.model_dump()).execute()
        return response.data[0]
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[PacienteEjercicio])
async def read_paciente_ejercicios(skip: int = 0, limit: int = 100, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_ejercicio").select("*").range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/paciente/{paciente_id}", response_model=List[PacienteEjercicio])
async def read_paciente_ejercicios_by_paciente(paciente_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if paciente exists
        paciente = supabase.table("paciente").select("id").eq("id", paciente_id).execute()
        if not paciente.data:
            raise HTTPException(status_code=404, detail="Patient not found")

        response = supabase.table("paciente_ejercicio").select("*").eq("paciente_id", paciente_id).execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/ejercicio/{ejercicio_id}", response_model=List[PacienteEjercicio])
async def read_paciente_ejercicios_by_ejercicio(ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        # Check if ejercicio exists
        ejercicio = supabase.table("ejercicio").select("id").eq("id", ejercicio_id).execute()
        if not ejercicio.data:
            raise HTTPException(status_code=404, detail="Exercise not found")

        response = supabase.table("paciente_ejercicio").select("*").eq("ejercicio_id", ejercicio_id).execute()
        return response.data
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{id}", response_model=PacienteEjercicio)
async def update_paciente_ejercicio(id: int, paciente_ejercicio: PacienteEjercicioCreate, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_ejercicio").update(paciente_ejercicio.model_dump()).eq("id", id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="PacienteEjercicio not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/paciente/{paciente_id}/ejercicio/{ejercicio_id}")
async def delete_paciente_ejercicio(paciente_id: int, ejercicio_id: int, supabase: Client = Depends(get_supabase_client)):
    try:
        response = supabase.table("paciente_ejercicio").delete().eq("paciente_id", paciente_id).eq("ejercicio_id", ejercicio_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Patient-Exercise relationship not found")
        return {"message": "Patient-Exercise relationship deleted successfully"}
    except HTTPException as he:
        raise he
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) 