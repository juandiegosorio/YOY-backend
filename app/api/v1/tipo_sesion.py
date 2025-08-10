from fastapi import APIRouter, HTTPException, Depends
from typing import List, Optional
from shared.config.database import get_supabase_client
from supabase import Client
from pydantic import BaseModel
from uuid import UUID

router = APIRouter(
    prefix="/tipos-sesion",
    tags=["tipos-sesion"]
)

# Pydantic models for session types
class CampoSesion(BaseModel):
    nombre: str
    tipo: str  # "text", "textarea", "number", "select", "checkbox"
    requerido: bool = True
    opciones: Optional[List[str]] = None  # For select fields
    placeholder: Optional[str] = None

class TipoSesionBase(BaseModel):
    nombre: str
    descripcion: Optional[str] = None
    campos: List[CampoSesion] = []
    activo: bool = True
    valor: float = 0

class TipoSesionCreate(TipoSesionBase):
    pass

class TipoSesionUpdate(TipoSesionBase):
    pass

class TipoSesion(TipoSesionBase):
    id: str
    terapeuta_id: str
    fecha_creacion: str
    fecha_actualizacion: str

    class Config:
        from_attributes = True

@router.post("/", response_model=TipoSesion)
async def create_tipo_sesion(
    tipo_sesion: TipoSesionCreate,
    terapeuta_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    """Create a new session type for a therapist"""
    try:
        # Validate valor > 0
        if tipo_sesion.valor is None or tipo_sesion.valor <= 0:
            raise HTTPException(status_code=400, detail="El valor debe ser mayor que 0")

        # Convert campos to JSONB format
        campos_json = [campo.dict() for campo in tipo_sesion.campos]
        
        data = {
            "nombre": tipo_sesion.nombre,
            "descripcion": tipo_sesion.descripcion,
            "terapeuta_id": terapeuta_id,
            "campos": campos_json,
            "activo": tipo_sesion.activo,
            "valor": tipo_sesion.valor
        }
        
        result = supabase.table('tipo_sesion').insert(data).execute()
        
        if not result.data:
            raise HTTPException(status_code=400, detail="Failed to create session type")
        
        return TipoSesion(**result.data[0])
    except Exception as e:
        if "nombre_terapeuta_unique" in str(e):
            raise HTTPException(status_code=400, detail="Ya existe un tipo de sesión con este nombre")
        raise HTTPException(status_code=500, detail=f"Error creating session type: {str(e)}")

@router.get("/", response_model=List[TipoSesion])
async def get_tipos_sesion(
    terapeuta_id: str,
    activo: Optional[bool] = None,
    supabase: Client = Depends(get_supabase_client)
):
    """Get all session types for a therapist"""
    try:
        query = supabase.table('tipo_sesion').select("*").eq('terapeuta_id', terapeuta_id)
        
        if activo is not None:
            query = query.eq('activo', activo)
        
        result = query.order('fecha_creacion', desc=True).execute()
        
        return [TipoSesion(**item) for item in result.data]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching session types: {str(e)}")

@router.get("/{tipo_sesion_id}", response_model=TipoSesion)
async def get_tipo_sesion(
    tipo_sesion_id: str,
    terapeuta_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    """Get a specific session type"""
    try:
        result = supabase.table('tipo_sesion').select("*").eq('id', tipo_sesion_id).eq('terapeuta_id', terapeuta_id).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session type not found")
        
        return TipoSesion(**result.data[0])
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching session type: {str(e)}")

@router.put("/{tipo_sesion_id}", response_model=TipoSesion)
async def update_tipo_sesion(
    tipo_sesion_id: str,
    tipo_sesion: TipoSesionUpdate,
    terapeuta_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    """Update a session type"""
    try:
        # Validate valor > 0
        if tipo_sesion.valor is None or tipo_sesion.valor <= 0:
            raise HTTPException(status_code=400, detail="El valor debe ser mayor que 0")

        # Convert campos to JSONB format
        campos_json = [campo.dict() for campo in tipo_sesion.campos]
        
        data = {
            "nombre": tipo_sesion.nombre,
            "descripcion": tipo_sesion.descripcion,
            "campos": campos_json,
            "activo": tipo_sesion.activo,
            "valor": tipo_sesion.valor,
            "fecha_actualizacion": "now()"
        }
        
        result = supabase.table('tipo_sesion').update(data).eq('id', tipo_sesion_id).eq('terapeuta_id', terapeuta_id).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session type not found")
        
        return TipoSesion(**result.data[0])
    except HTTPException:
        raise
    except Exception as e:
        if "nombre_terapeuta_unique" in str(e):
            raise HTTPException(status_code=400, detail="Ya existe un tipo de sesión con este nombre")
        raise HTTPException(status_code=500, detail=f"Error updating session type: {str(e)}")

@router.delete("/{tipo_sesion_id}")
async def delete_tipo_sesion(
    tipo_sesion_id: str,
    terapeuta_id: str,
    supabase: Client = Depends(get_supabase_client)
):
    """Delete a session type"""
    try:
        # Check if there are any sessions using this type
        sessions_result = supabase.table('sesion').select("id").eq('tipo_sesion_id', tipo_sesion_id).execute()
        
        if sessions_result.data:
            raise HTTPException(status_code=400, detail="No se puede eliminar este tipo de sesión porque tiene sesiones asociadas")
        
        result = supabase.table('tipo_sesion').delete().eq('id', tipo_sesion_id).eq('terapeuta_id', terapeuta_id).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session type not found")
        
        return {"message": "Session type deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting session type: {str(e)}") 