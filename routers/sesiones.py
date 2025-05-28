from fastapi import APIRouter, HTTPException, Depends, Query
from typing import List, Optional
from database import get_supabase_client
from models import Sesion, SesionCreate, TipoSesion
from supabase import Client

router = APIRouter(
    prefix="/sesiones",
    tags=["sesiones"]
)

@router.post("/", response_model=Sesion)
async def create_sesion(sesion: SesionCreate, supabase: Client = Depends(get_supabase_client)):
    """Create a new session (psicoterapia or psicodelica)"""
    try:
        # Convert the model to dict and handle datetime serialization
        sesion_data = sesion.model_dump()
        
        # Convert datetime to ISO string for database storage
        if 'fecha' in sesion_data and sesion_data['fecha']:
            if hasattr(sesion_data['fecha'], 'isoformat'):
                sesion_data['fecha'] = sesion_data['fecha'].isoformat()
        
        response = supabase.table("sesion").insert(sesion_data).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/", response_model=List[Sesion])
async def read_sesiones(
    skip: int = 0, 
    limit: int = 100, 
    tipo_sesion: Optional[TipoSesion] = Query(None, description="Filter by session type"),
    paciente_id: Optional[int] = Query(None, description="Filter by patient ID"),
    terapeuta_id: Optional[str] = Query(None, description="Filter by therapist ID"),
    supabase: Client = Depends(get_supabase_client)
):
    """Get all sessions with optional filters"""
    try:
        query = supabase.table("sesion").select("*")
        
        # Apply filters
        if tipo_sesion:
            query = query.eq("tipo_sesion", tipo_sesion.value)
        if paciente_id:
            query = query.eq("paciente_id", paciente_id)
        if terapeuta_id:
            query = query.eq("terapeuta_id", terapeuta_id)
        
        response = query.range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{sesion_id}", response_model=Sesion)
async def read_sesion(sesion_id: int, supabase: Client = Depends(get_supabase_client)):
    """Get a specific session by ID"""
    try:
        response = supabase.table("sesion").select("*").eq("id", sesion_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/paciente/{paciente_id}", response_model=List[Sesion])
async def read_sesiones_by_paciente(
    paciente_id: int, 
    tipo_sesion: Optional[TipoSesion] = Query(None, description="Filter by session type"),
    supabase: Client = Depends(get_supabase_client)
):
    """Get all sessions for a specific patient"""
    try:
        query = supabase.table("sesion").select("*").eq("paciente_id", paciente_id)
        
        if tipo_sesion:
            query = query.eq("tipo_sesion", tipo_sesion.value)
            
        response = query.order("fecha", desc=True).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/terapeuta/{terapeuta_id}", response_model=List[Sesion])
async def read_sesiones_by_terapeuta(
    terapeuta_id: str, 
    tipo_sesion: Optional[TipoSesion] = Query(None, description="Filter by session type"),
    supabase: Client = Depends(get_supabase_client)
):
    """Get all sessions for a specific therapist"""
    try:
        query = supabase.table("sesion").select("*").eq("terapeuta_id", terapeuta_id)
        
        if tipo_sesion:
            query = query.eq("tipo_sesion", tipo_sesion.value)
            
        response = query.order("fecha", desc=True).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{sesion_id}", response_model=Sesion)
async def update_sesion(sesion_id: int, sesion: SesionCreate, supabase: Client = Depends(get_supabase_client)):
    """Update an existing session"""
    try:
        response = supabase.table("sesion").update(sesion.model_dump()).eq("id", sesion_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{sesion_id}")
async def delete_sesion(sesion_id: int, supabase: Client = Depends(get_supabase_client)):
    """Delete a session"""
    try:
        response = supabase.table("sesion").delete().eq("id", sesion_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión not found")
        return {"message": "Sesión deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))