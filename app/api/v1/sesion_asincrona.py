from fastapi import APIRouter, HTTPException, Depends, status, Request, Query
from typing import List, Optional
from datetime import datetime, timedelta
import uuid
import json

from shared.config.database import get_supabase_client
from supabase import Client
from shared.models.base import (
    SesionBorradorCreate, 
    SesionBorradorUpdate, 
    SesionBorradorResponse, 
    BorradorListResponse,
    ProgresoResponse,
    DatosSesionBorrador,
    EstadoBorradorSesion,
    ArchivoVideoInfo,
    TaskStartResponse
)
from app.api.v1.auth import get_current_user
from celery_worker.tasks import transcribe_video, analyze_session

router = APIRouter(prefix="/sesiones-asincronas", tags=["sesiones-asincronas"])

def create_session_draft_response(draft_row) -> SesionBorradorResponse:
    """Helper function to create a SesionBorradorResponse from database row"""
    # Extract data from datos_sesion JSONB field
    datos_sesion = draft_row.get('datos_sesion', {})
    if isinstance(datos_sesion, str):
        try:
            datos_sesion = json.loads(datos_sesion)
        except json.JSONDecodeError:
            datos_sesion = {}
    
    return SesionBorradorResponse(
        id=str(draft_row['id']),
        terapeuta_id=str(draft_row['terapeuta_id']),
        paciente_id=str(draft_row['paciente_id']),
        datos_sesion=datos_sesion,
        archivo_video_info=draft_row.get('archivo_video_info'),
        estado=draft_row['estado'],
        progreso_general=draft_row.get('progreso_general', 0),
        trabajo_actual=draft_row.get('trabajo_actual'),
        mensaje_error=draft_row.get('mensaje_error'),
        created_at=draft_row['created_at'],
        updated_at=draft_row['updated_at'],
        expires_at=draft_row['expires_at'],
        # Flattened fields from datos_sesion
        titulo=datos_sesion.get('titulo'),
        descripcion=datos_sesion.get('descripcion'),
        tipo_sesion_id=datos_sesion.get('tipo_sesion_id'),
        fecha=datos_sesion.get('fecha'),
        numero_sesion=datos_sesion.get('numero_sesion'),
        num_voces=datos_sesion.get('num_voces'),
        notas=datos_sesion.get('notas'),
        temas_importantes=datos_sesion.get('temas_importantes'),
        intencion=datos_sesion.get('intencion'),
        observaciones=datos_sesion.get('observaciones'),
        campos_datos=datos_sesion.get('campos_datos')
    )

def create_progreso_response(draft_row) -> ProgresoResponse:
    """Helper function to create a ProgresoResponse from database row"""
    datos_sesion = draft_row.get('datos_sesion', {})
    if isinstance(datos_sesion, str):
        try:
            datos_sesion = json.loads(datos_sesion)
        except json.JSONDecodeError:
            datos_sesion = {}
    
    # Handle datetime parsing
    created_at = draft_row.get('created_at')
    if created_at and isinstance(created_at, str):
        try:
            created_at = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
        except ValueError:
            created_at = None
    
    return ProgresoResponse(
        draft_id=str(draft_row['id']),
        estado=draft_row['estado'],
        progreso=draft_row.get('progreso_general', 0),
        mensaje_error=draft_row.get('mensaje_error'),
        trabajo_actual=draft_row.get('trabajo_actual'),
        archivo_video_info=draft_row.get('archivo_video_info'),
        titulo=datos_sesion.get('titulo'),
        descripcion=datos_sesion.get('descripcion'),
        tipo_sesion_id=datos_sesion.get('tipo_sesion_id'),
        fecha=datos_sesion.get('fecha'),
        numero_sesion=datos_sesion.get('numero_sesion'),
        num_voces=datos_sesion.get('num_voces'),
        notas=datos_sesion.get('notas'),
        temas_importantes=datos_sesion.get('temas_importantes'),
        intencion=datos_sesion.get('intencion'),
        observaciones=datos_sesion.get('observaciones'),
        campos_datos=datos_sesion.get('campos_datos'),
        created_at=created_at
    )

@router.post("/drafts", response_model=ProgresoResponse)
async def create_session_draft(
    draft_data: SesionBorradorCreate,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Create a new session draft"""
    try:
        # Generate UUID for the draft
        draft_id = str(uuid.uuid4())
        
        # Convert datos_sesion to JSON for database storage
        datos_sesion_dict = draft_data.datos_sesion.dict()
        
        # Calculate expiration time (24 hours from now)
        now = datetime.utcnow()
        expires_at = now + timedelta(hours=24)
        
        # Create the draft record
        draft_record = {
            "id": draft_id,
            "terapeuta_id": current_user['id'],
            "paciente_id": draft_data.paciente_id,
            "datos_sesion": datos_sesion_dict,
            "archivo_video_info": draft_data.archivo_video_info.dict() if draft_data.archivo_video_info else {},
            "estado": EstadoBorradorSesion.borrador.value,
            "progreso_general": 0,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "expires_at": expires_at.isoformat()
        }
        
        result = supabase.table("sesion_borrador_temporal").insert(draft_record).execute()
        
        if not result.data:
            raise HTTPException(status_code=500, detail="Failed to create session draft")
        
        return create_progreso_response(result.data[0])
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error creating session draft: {str(e)}")

@router.get("/drafts/paciente/{paciente_id}", response_model=BorradorListResponse)
async def get_patient_drafts(
    paciente_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Get all active drafts for a patient"""
    try:
        # Get current timestamp for filtering expired drafts
        now = datetime.utcnow().isoformat()
        
        result = supabase.table("sesion_borrador_temporal").select("*").eq(
            "paciente_id", paciente_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).gt(
            "expires_at", now
        ).neq(
            "estado", EstadoBorradorSesion.completado.value
        ).order("updated_at", desc=True).execute()
        
        drafts = []
        for row in result.data:
            try:
                draft_response = create_progreso_response(row)
                drafts.append(draft_response)
            except Exception as e:
                print(f"Error creating progreso response for row {row}: {str(e)}")
                # Log the problematic row for debugging
                print(f"Problematic row: {row}")
                raise e
        
        return BorradorListResponse(borradores=drafts, total=len(drafts))
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching patient drafts: {str(e)}")

@router.put("/drafts/{draft_id}", response_model=ProgresoResponse)
async def update_session_draft(
    draft_id: str,
    draft_update: SesionBorradorUpdate,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Update an existing session draft"""
    try:
        # Convert datos_sesion to dict
        datos_sesion_dict = draft_update.datos_sesion.dict()
        
        # Update the draft record
        update_data = {
            "datos_sesion": datos_sesion_dict,
            "updated_at": datetime.utcnow().isoformat()
        }
        
        # Update video info if provided
        if draft_update.archivo_video_info:
            update_data["archivo_video_info"] = draft_update.archivo_video_info.dict()
        
        result = supabase.table("sesion_borrador_temporal").update(update_data).eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
        
        return create_progreso_response(result.data[0])
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error updating session draft: {str(e)}")

@router.get("/progress/{draft_id}", response_model=ProgresoResponse)
async def get_draft_progress(
    draft_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Get processing progress for a draft"""
    try:
        result = supabase.table("sesion_borrador_temporal").select("*").eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
        
        return create_progreso_response(result.data[0])
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching draft progress: {str(e)}")

@router.delete("/drafts/{draft_id}")
async def delete_session_draft(
    draft_id: str,
    preserve_video: bool = Query(False, description="Preserve S3 video when deleting draft (used when session is successfully saved)"),
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Delete a session draft and optionally its S3 video if present"""
    try:
        # Fetch draft to get S3 info before deleting
        draft_result = supabase.table("sesion_borrador_temporal").select("*").eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        if not draft_result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
        draft = draft_result.data[0]
        archivo_video_info = draft.get('archivo_video_info', {})
        s3_file_key = archivo_video_info.get('file_key')
        video_url = archivo_video_info.get('video_url')
        # Extract file_key from video_url if not present
        if not s3_file_key and video_url and video_url.startswith('/aws-s3/files/'):
            s3_file_key = video_url.replace('/aws-s3/files/', '')

        # Delete draft from DB
        result = supabase.table("sesion_borrador_temporal").delete().eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")

        # Delete from S3 only if preserve_video is False
        if s3_file_key and not preserve_video:
            from .aws_bucket import delete_s3_object_direct
            success = delete_s3_object_direct(s3_file_key, current_user["id"], current_user["role"])
            if success:
                print(f"Successfully deleted S3 video: {s3_file_key}")
            else:
                print(f"Failed to delete S3 video: {s3_file_key}")
        elif s3_file_key and preserve_video:
            print(f"Preserving S3 video: {s3_file_key} (draft deleted but video kept for saved session)")

        return {"message": "Session draft deleted successfully" + (" (video preserved)" if preserve_video else " (video deleted)")}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting session draft: {str(e)}")

@router.get("/drafts/{draft_id}/resume-upload")
async def get_resume_upload_info(
    draft_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Get upload resume information for a draft"""
    try:
        result = supabase.table("sesion_borrador_temporal").select("archivo_video_info").eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
        
        archivo_video_info = result.data[0].get('archivo_video_info', {})
        
        return {
            "draft_id": draft_id,
            "can_resume": bool(archivo_video_info.get('upload_url')),
            "upload_url": archivo_video_info.get('upload_url'),
            "uploaded_bytes": archivo_video_info.get('uploaded_bytes', 0),
            "total_bytes": archivo_video_info.get('total_bytes', 0),
            "estado_upload": archivo_video_info.get('estado_upload', 'borrador')
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error getting resume upload info: {str(e)}")

@router.post("/start-transcription/{draft_id}", response_model=TaskStartResponse)
async def start_transcription(
    draft_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Start background video transcription for a draft"""
    try:
        print(f"🔍 Starting transcription for draft: {draft_id}")
        
        # Get draft data to validate and extract video info
        result = supabase.table("sesion_borrador_temporal").select("*").eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        
        print(f"📊 Database result: {len(result.data) if result.data else 0} records found")
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
            
        draft_data = result.data[0]
        video_info = draft_data.get('archivo_video_info', {})
        datos_sesion = draft_data.get('datos_sesion', {})
        
        print(f"📹 Video info keys: {list(video_info.keys())}")
        print(f"📋 Datos sesion keys: {list(datos_sesion.keys())}")
        
        # Check if video is uploaded to S3
        s3_url = video_info.get('video_url')
        s3_file_key = video_info.get('file_key') or video_info.get('file_id')
        
        # If s3_file_key is still None, extract from video_url path
        if not s3_file_key and s3_url and s3_url.startswith('/aws-s3/files/'):
            # Extract file key from path: /aws-s3/files/therapist_id/patient_id/filename.mp4
            s3_file_key = s3_url.replace('/aws-s3/files/', '')
        
        print(f"🌐 S3 URL: {s3_url}")
        print(f"🗝️ S3 File Key: {s3_file_key}")
        
        if not s3_url or not s3_file_key:
            raise HTTPException(status_code=400, detail="No video uploaded to S3 for transcription")
            
        # Get number of speakers
        num_voces = datos_sesion.get('num_voces', 2)
        print(f"🎤 Number of speakers: {num_voces}")
        
        # Start background transcription task
        print(f"🚀 Dispatching task to Celery...")
        task = transcribe_video.delay(draft_id, s3_file_key, s3_url, num_voces)
        print(f"✅ Task dispatched with ID: {task.id}")
        
        return TaskStartResponse(
            message="Transcription started in background", 
            draft_id=draft_id,
            task_id=task.id
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Error in start_transcription: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Error starting transcription: {str(e)}")

@router.post("/start-analysis/{draft_id}", response_model=TaskStartResponse)
async def start_analysis(
    draft_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Start background AI analysis for a draft"""
    try:
        # Get draft data to validate transcript exists
        result = supabase.table("sesion_borrador_temporal").select("*").eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
            
        draft_data = result.data[0]
        video_info = draft_data.get('archivo_video_info', {})
        transcript = video_info.get('transcript')
        
        if not transcript:
            raise HTTPException(status_code=400, detail="No transcript available for analysis. Please generate transcript first.")
            
        # Start background analysis task
        task = analyze_session.delay(draft_id)
        
        return TaskStartResponse(
            message="AI analysis started in background", 
            draft_id=draft_id,
            task_id=task.id
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error starting analysis: {str(e)}")

@router.post("/start-processing/{draft_id}", response_model=TaskStartResponse)
async def start_video_processing(
    draft_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Start complete async video processing (transcription + analysis) for a draft"""
    try:
        # Get draft data to validate and extract video info
        result = supabase.table("sesion_borrador_temporal").select("*").eq(
            "id", draft_id
        ).eq(
            "terapeuta_id", current_user['id']
        ).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Session draft not found")
            
        draft_data = result.data[0]
        video_info = draft_data.get('archivo_video_info', {})
        datos_sesion = draft_data.get('datos_sesion', {})
        
        # Check if video is uploaded to S3
        s3_url = video_info.get('video_url')
        s3_file_key = video_info.get('file_key') or video_info.get('file_id')
        
        # If s3_file_key is still None, extract from video_url path
        if not s3_file_key and s3_url and s3_url.startswith('/aws-s3/files/'):
            # Extract file key from path: /aws-s3/files/therapist_id/patient_id/filename.mp4
            s3_file_key = s3_url.replace('/aws-s3/files/', '')
        
        if not s3_url or not s3_file_key:
            raise HTTPException(status_code=400, detail="No video uploaded for processing")
            
        # Get number of speakers
        num_voces = datos_sesion.get('num_voces', 2)
        
        # Start transcription first, then chain analysis
        from celery import chain
        
        # Create a chain: transcription -> analysis
        job = chain(
            transcribe_video.s(draft_id, s3_file_key, s3_url, num_voces),
            analyze_session.s(draft_id)
        )
        
        result = job.apply_async()
        
        return TaskStartResponse(
            message="Complete video processing started (transcription + analysis)", 
            draft_id=draft_id,
            job_id=result.id
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error starting video processing: {str(e)}") 