from fastapi import APIRouter, HTTPException, Depends, Query, BackgroundTasks, File, UploadFile, Form, status, Request
from typing import List, Optional
import os
import tempfile
import time
import traceback
import asyncio
import requests
from elevenlabs.client import ElevenLabs
from shared.config.database import get_supabase_client
from shared.models.base import (
    Sesion, SesionCreate, TipoSesion, TranscriptionResponse, VideoUploadResponse, 
    TranscribeWithDriveUrlResponse, WordDetail, ElevenLabsResponse, ScriptSegment, 
    EnhancedTranscriptionResponse
)
from shared.config.settings import get_settings
from supabase import Client
from app.api.v1.auth import get_current_user
from app.api.v1.aws_bucket import get_s3_client
from celery_worker.tasks import analyze_existing_session

router = APIRouter(
    prefix="/sesiones",
    tags=["sesiones"]
)

def transcribe_video_with_elevenlabs_full(file_path: str, api_key: str, num_speakers: int = 2) -> ElevenLabsResponse:
    """Transcribe video using ElevenLabs and return full response with diarization"""
    try:
        print(f"🔑 Initializing ElevenLabs client...")
        elevenlabs = ElevenLabs(api_key=api_key)
        
        print(f"📂 Opening file: {file_path}")
        with open(file_path, 'rb') as audio_file:
            print(f"🎤 Calling ElevenLabs speech-to-text API with diarization (num_speakers={num_speakers})...")
            transcript_obj = elevenlabs.speech_to_text.convert(
                file=audio_file,
                model_id="scribe_v1",
                diarize=True,
                num_speakers=num_speakers
            )
        
        # Convert the response to our models
        words = []
        if hasattr(transcript_obj, 'words') and transcript_obj.words:
            for word in transcript_obj.words:
                words.append(WordDetail(
                    text=word.text if hasattr(word, 'text') else "",
                    type=word.type if hasattr(word, 'type') else "word",
                    logprob=word.logprob if hasattr(word, 'logprob') else None,
                    start=word.start if hasattr(word, 'start') else 0.0,
                    end=word.end if hasattr(word, 'end') else 0.0,
                    speaker_id=word.speaker_id if hasattr(word, 'speaker_id') else None
                ))
        
        response = ElevenLabsResponse(
            language_code=transcript_obj.language_code if hasattr(transcript_obj, 'language_code') else "en",
            language_probability=transcript_obj.language_probability if hasattr(transcript_obj, 'language_probability') else 0.0,
            text=transcript_obj.text if hasattr(transcript_obj, 'text') else "",
            words=words
        )
        
        print(f"✅ Full transcription successful:")
        print(f"   - Text length: {len(response.text)} characters")
        print(f"   - Words count: {len(response.words)}")
        print(f"   - Language: {response.language_code} ({response.language_probability:.2%} confidence)")
        
        return response
    except Exception as e:
        print(f"❌ ElevenLabs transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full ElevenLabs traceback:")
        traceback.print_exc()
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Transcription failed: {error_detail}")

def format_transcript_as_script(elevenlabs_response: ElevenLabsResponse) -> List[ScriptSegment]:
    """Format ElevenLabs response as a script with speaker segments"""
    try:
        segments = []
        current_speaker = None
        current_segment_text = ""
        current_start_time = 0.0
        current_end_time = 0.0
        
        # Map of speaker_id to readable labels
        speaker_map = {}
        speaker_counter = 1
        
        for word in elevenlabs_response.words:
            speaker_id = word.speaker_id or "unknown"
            
            # Assign readable labels to speakers
            if speaker_id not in speaker_map:
                speaker_map[speaker_id] = f"Speaker {speaker_counter}"
                speaker_counter += 1
            
            # Check if we need to start a new segment
            if current_speaker != speaker_id:
                # Save previous segment if it exists
                if current_speaker is not None and current_segment_text.strip():
                    segments.append(ScriptSegment(
                        speaker_id=current_speaker,
                        speaker_label=speaker_map[current_speaker],
                        start_time=format_time(current_start_time),
                        end_time=format_time(current_end_time),
                        text=current_segment_text.strip()
                    ))
                
                # Start new segment
                current_speaker = speaker_id
                current_segment_text = word.text
                current_start_time = word.start
                current_end_time = word.end
            else:
                # Continue current segment
                current_segment_text += f" {word.text}" if word.type == "word" else word.text
                current_end_time = word.end
        
        # Don't forget the last segment
        if current_speaker is not None and current_segment_text.strip():
            segments.append(ScriptSegment(
                speaker_id=current_speaker,
                speaker_label=speaker_map[current_speaker],
                start_time=format_time(current_start_time),
                end_time=format_time(current_end_time),
                text=current_segment_text.strip()
            ))
        
        print(f"✅ Script formatting completed: {len(segments)} segments, {len(speaker_map)} speakers")
        return segments
    except Exception as e:
        print(f"❌ Script formatting error: {str(e)}")
        return []

def format_script_segments_as_text(script_segments: List[ScriptSegment]) -> str:
    """Convert script segments to formatted text for database storage"""
    try:
        if not script_segments:
            return ""
        
        formatted_lines = []
        for segment in script_segments:
            line = f"{segment.speaker_label} [{segment.start_time} - {segment.end_time}]: {segment.text}"
            formatted_lines.append(line)
        
        return "\n\n".join(formatted_lines)
    except Exception as e:
        print(f"❌ Error formatting script segments as text: {str(e)}")
        return ""

def format_time(seconds: float) -> str:
    """Format time in seconds to MM:SS format"""
    minutes = int(seconds // 60)
    seconds = int(seconds % 60)
    return f"{minutes:02d}:{seconds:02d}"

async def get_or_create_legacy_session_type(session_type: str, terapeuta_id: str, supabase: Client) -> str:
    """Get or create a session type for legacy session types (psicoterapia, psicodelica)"""
    try:
        # Try to find existing session type for this therapist
        result = supabase.table('tipo_sesion').select("id").eq('nombre', session_type).eq('terapeuta_id', terapeuta_id).execute()
        
        if result.data:
            return result.data[0]['id']
        
        # Create default session type if it doesn't exist
        session_type_data = {
            'nombre': session_type,
            'descripcion': f'Tipo de sesión {session_type} (creado automáticamente)',
            'terapeuta_id': terapeuta_id,
            'campos': [],  # Empty fields for legacy types
            'activo': True
        }
        
        result = supabase.table('tipo_sesion').insert(session_type_data).execute()
        
        if result.data:
            return result.data[0]['id']
        else:
            raise HTTPException(status_code=500, detail=f"No se pudo crear el tipo de sesión {session_type}")
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener/crear tipo de sesión: {str(e)}")

def transcribe_video_with_elevenlabs(file_path: str, api_key: str, num_speakers: int = 2) -> str:
    """Legacy function for backward compatibility - returns just text"""
    try:
        full_response = transcribe_video_with_elevenlabs_full(file_path, api_key, num_speakers)
        return full_response.text
    except Exception as e:
        raise e

def upload_to_google_drive(file_path: str, filename: str, folder_name: Optional[str] = None) -> tuple[str, str]:
    """Upload file to Google Drive and return (file_url, file_id)"""
    try:
        print(f"🔑 Initializing Google Drive API...")
        
        # For now, we'll create a simple public sharing URL
        # In production, you would use proper Google Drive API with credentials
        # This is a placeholder implementation
        
        # Since we don't have Google Drive credentials configured in the backend,
        # we'll return a placeholder URL that indicates the file was processed
        # The actual Google Drive upload should be handled by the frontend
        file_id = f"temp_id_{int(time.time())}"
        file_url = f"https://drive.google.com/file/d/{file_id}/view"
        
        print(f"✅ File 'uploaded' to Google Drive: {file_url}")
        return file_url, file_id
        
    except Exception as e:
        print(f"❌ Google Drive upload error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full Google Drive traceback:")
        traceback.print_exc()
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Google Drive upload failed: {error_detail}")

def cleanup_temp_file(file_path: str):
    """Clean up temporary file"""
    try:
        if os.path.exists(file_path):
            os.unlink(file_path)
            print(f"✅ Cleaned up temp file: {file_path}")
    except Exception as e:
        print(f"❌ Failed to cleanup temp file {file_path}: {str(e)}")

async def download_video_from_s3(s3_file_key: str, current_user: dict) -> str:
    """Download video from S3 and return temporary file path"""
    try:
        settings = get_settings()
        
        if not settings.s3_bucket_name:
            raise HTTPException(status_code=500, detail="S3 bucket name not configured. Please set S3_BUCKET_NAME environment variable")
        
        if not settings.aws_access_key_id or not settings.aws_secret_access_key:
            raise HTTPException(status_code=500, detail="AWS credentials not configured. Please set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY environment variables")
        
        s3_client = get_s3_client()
        
        # Generate presigned download URL
        download_url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': settings.s3_bucket_name, 'Key': s3_file_key},
            ExpiresIn=3600  # 1 hour
        )
        
        print(f"📥 Downloading video from S3: {s3_file_key}")
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        temp_file_path = temp_file.name
        temp_file.close()
        
        # Download file from S3
        response = requests.get(download_url, stream=True)
        response.raise_for_status()
        
        with open(temp_file_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        file_size = os.path.getsize(temp_file_path)
        print(f"✅ Downloaded video from S3, size: {file_size} bytes")
        
        return temp_file_path
        
    except Exception as e:
        print(f"❌ S3 download error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to download video from S3: {str(e)}")

@router.post("/upload-and-transcribe", response_model=VideoUploadResponse)
async def upload_and_transcribe_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    patient_name: Optional[str] = Form(None),
    session_date: Optional[str] = Form(None),
    num_voces: int = Form(2, description="Number of speakers in the video for better transcription accuracy")
):
    """Upload video file, transcribe it with ElevenLabs, and upload to Google Drive"""
    temp_file_path = None
    try:
        print(f"👥 Number of speakers specified: {num_voces}")
        settings = get_settings()
        
        if not settings.elevenlabs_api_key:
            raise HTTPException(status_code=500, detail="ElevenLabs API key not configured")
        
        # Validate file type
        if not file.content_type or not file.content_type.startswith('video/'):
            raise HTTPException(status_code=400, detail="Please upload a valid video file")
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        temp_file_path = temp_file.name
        temp_file.close()
        
        print(f"📁 Created temp file: {temp_file_path}")
        
        # Save uploaded file to temporary location
        with open(temp_file_path, 'wb') as f:
            content = await file.read()
            f.write(content)
        
        file_size = os.path.getsize(temp_file_path)
        print(f"✅ File saved, size: {file_size} bytes")
        
        # Start transcription and upload simultaneously
        print(f"🚀 Starting parallel transcription (num_speakers={num_voces}) and upload...")
        start_time = time.time()
        
        # Create tasks for parallel execution
        transcription_task = asyncio.create_task(
            asyncio.to_thread(transcribe_video_with_elevenlabs, temp_file_path, settings.elevenlabs_api_key, num_voces)
        )
        
        # Generate filename for Google Drive
        original_filename = file.filename or "video.mp4"
        extension = original_filename.split('.')[-1] if '.' in original_filename else 'mp4'
        
        # New naming format: {patientName}_{sessiondate}_sesion_{numberofsession}_{typeofsession}
        filename_parts = []
        
        if patient_name:
            filename_parts.append(patient_name.replace(' ', '_'))
        
        if session_date:
            filename_parts.append(session_date)
        
        # For backend, we don't have session number and type directly
        # The frontend will handle the naming, so we'll use a simpler format
        timestamp = int(time.time())
        filename_parts.append(f"backend_{timestamp}")
        
        drive_filename = f"{'_'.join(filename_parts)}.{extension}"
        
        upload_task = asyncio.create_task(
            asyncio.to_thread(upload_to_google_drive, temp_file_path, drive_filename, patient_name)
        )
        
        # Wait for both tasks to complete
        transcript, (drive_url, file_id) = await asyncio.gather(transcription_task, upload_task)
        
        processing_time = time.time() - start_time
        print(f"✅ Both tasks completed in {processing_time:.2f} seconds")
        
        # Schedule cleanup of temporary file
        background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        return VideoUploadResponse(
            video_url=drive_url,
            file_id=file_id,
            transcript=transcript,
            status="completed",
            processing_time=processing_time
        )
        
    except Exception as e:
        print(f"❌ Upload and transcribe error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Cleanup temp file if it exists
        if temp_file_path:
            background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Upload and transcription failed: {error_detail}")

@router.post("/transcribe-file", response_model=TranscriptionResponse)
async def transcribe_uploaded_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    num_voces: int = Form(2, description="Number of speakers in the video for better transcription accuracy")
):
    """Transcribe an uploaded video file using ElevenLabs"""
    temp_file_path = None
    try:
        print(f"👥 Number of speakers specified: {num_voces}")
        settings = get_settings()
        
        if not settings.elevenlabs_api_key:
            raise HTTPException(status_code=500, detail="ElevenLabs API key not configured")
        
        # Validate file type
        if not file.content_type or not file.content_type.startswith('video/'):
            raise HTTPException(status_code=400, detail="Please upload a valid video file")
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        temp_file_path = temp_file.name
        temp_file.close()
        
        print(f"📁 Created temp file: {temp_file_path}")
        
        # Save uploaded file to temporary location
        with open(temp_file_path, 'wb') as f:
            content = await file.read()
            f.write(content)
        
        file_size = os.path.getsize(temp_file_path)
        print(f"✅ File saved, size: {file_size} bytes")
        
        # Transcribe with ElevenLabs
        print(f"🎤 Starting transcription with ElevenLabs (num_speakers={num_voces})...")
        start_time = time.time()
        transcript = transcribe_video_with_elevenlabs(temp_file_path, settings.elevenlabs_api_key, num_voces)
        processing_time = time.time() - start_time
        print(f"✅ Transcription completed in {processing_time:.2f} seconds")
        
        # Schedule cleanup
        background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        return TranscriptionResponse(
            transcript=transcript,
            video_url="",  # No URL since this is just transcription
            status="completed",
            processing_time=processing_time
        )
        
    except Exception as e:
        print(f"❌ Transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Cleanup temp file if it exists
        if temp_file_path:
            background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Transcription failed: {error_detail}")

@router.post("/transcribe-with-drive-url", response_model=TranscribeWithDriveUrlResponse)
async def transcribe_file_with_drive_url(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    drive_url: str = Form(...),
    drive_file_id: str = Form(...),
    patient_name: Optional[str] = Form(None),
    session_date: Optional[str] = Form(None),
    num_voces: int = Form(2, description="Number of speakers in the video for better transcription accuracy")
):
    """Transcribe an uploaded video file and return transcript with the provided Google Drive URL"""
    temp_file_path = None
    try:
        print(f"🔍 Starting transcription for file with Google Drive URL: {drive_url}")
        print(f"👥 Number of speakers specified: {num_voces}")
        settings = get_settings()
        
        if not settings.elevenlabs_api_key:
            raise HTTPException(status_code=500, detail="ElevenLabs API key not configured")
        
        # Validate file type
        if not file.content_type or not file.content_type.startswith('video/'):
            raise HTTPException(status_code=400, detail="Please upload a valid video file")
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        temp_file_path = temp_file.name
        temp_file.close()
        
        print(f"📁 Created temp file: {temp_file_path}")
        
        # Save uploaded file to temporary location
        with open(temp_file_path, 'wb') as f:
            content = await file.read()
            f.write(content)
        
        file_size = os.path.getsize(temp_file_path)
        print(f"✅ File saved, size: {file_size} bytes")
        print(f"📋 Patient: {patient_name}, Session Date: {session_date}")
        print(f"🔗 Google Drive URL: {drive_url}")
        print(f"🆔 Google Drive File ID: {drive_file_id}")
        
        # Transcribe with ElevenLabs
        print(f"🎤 Starting transcription with ElevenLabs (num_speakers={num_voces})...")
        start_time = time.time()
        transcript = transcribe_video_with_elevenlabs(temp_file_path, settings.elevenlabs_api_key, num_voces)
        processing_time = time.time() - start_time
        print(f"✅ Transcription completed in {processing_time:.2f} seconds")
        
        # Schedule cleanup
        background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        return TranscribeWithDriveUrlResponse(
            transcript=transcript,
            video_url=drive_url,  # Return the original Google Drive URL
            status="completed",
            processing_time=processing_time
        )
        
    except Exception as e:
        print(f"❌ Transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Cleanup temp file if it exists
        if temp_file_path:
            background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Transcription failed: {error_detail}")

@router.post("/transcribe-with-drive-url-enhanced", response_model=EnhancedTranscriptionResponse)
async def transcribe_file_with_drive_url_enhanced(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    drive_url: Optional[str] = Form(None),
    drive_file_id: Optional[str] = Form(None),
    s3_url: Optional[str] = Form(None),
    s3_file_key: Optional[str] = Form(None),
    patient_name: Optional[str] = Form(None),
    session_date: Optional[str] = Form(None),
    num_voces: int = Form(2, description="Number of speakers in the video for better transcription accuracy")
):
    """Transcribe an uploaded video file and return enhanced transcript with diarization and script format - supports both Google Drive and S3"""
    temp_file_path = None
    try:
        # Determine the source (Google Drive or S3)
        video_url = None
        video_identifier = None
        
        if s3_url and s3_file_key:
            video_url = s3_url
            video_identifier = s3_file_key
            print(f"🔍 Starting enhanced transcription for file with S3 URL: {s3_url}")
            print(f"🔑 S3 File Key: {s3_file_key}")
        elif drive_url and drive_file_id:
            video_url = drive_url
            video_identifier = drive_file_id
            print(f"🔍 Starting enhanced transcription for file with legacy Google Drive URL: {drive_url}")
            print(f"🆔 Google Drive File ID: {drive_file_id}")
        else:
            raise HTTPException(status_code=400, detail="S3 parameters required (Google Drive support is legacy)")
        
        print(f"👥 Number of speakers specified: {num_voces}")
        settings = get_settings()
        
        if not settings.elevenlabs_api_key:
            raise HTTPException(status_code=500, detail="ElevenLabs API key not configured")
        
        # Validate file type
        if not file.content_type or not file.content_type.startswith('video/'):
            raise HTTPException(status_code=400, detail="Please upload a valid video file")
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        temp_file_path = temp_file.name
        temp_file.close()
        
        print(f"📁 Created temp file: {temp_file_path}")
        
        # Save uploaded file to temporary location
        with open(temp_file_path, 'wb') as f:
            content = await file.read()
            f.write(content)
        
        file_size = os.path.getsize(temp_file_path)
        print(f"✅ File saved, size: {file_size} bytes")
        print(f"📋 Patient: {patient_name}, Session Date: {session_date}")
        print(f"🔗 Video URL: {video_url}")
        print(f"🆔 Video Identifier: {video_identifier}")
        
        # Transcribe with ElevenLabs (full response)
        print(f"🎤 Starting enhanced transcription with ElevenLabs (num_speakers={num_voces})...")
        start_time = time.time()
        elevenlabs_response = transcribe_video_with_elevenlabs_full(temp_file_path, settings.elevenlabs_api_key, num_voces)
        
        # Format as script with speaker diarization
        print("📝 Formatting transcript as script...")
        script_segments = format_transcript_as_script(elevenlabs_response)
        
        # Convert script segments to formatted text for database storage
        script_text = format_script_segments_as_text(script_segments)
        
        processing_time = time.time() - start_time
        print(f"✅ Enhanced transcription completed in {processing_time:.2f} seconds")
        
        # Schedule cleanup
        background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        return EnhancedTranscriptionResponse(
            transcript=elevenlabs_response.text,
            script_segments=script_segments,
            script_text=script_text,
            video_url=video_url,  # Return the original video URL (S3 or Google Drive)
            status="completed",
            processing_time=processing_time,
            language_code=elevenlabs_response.language_code,
            language_probability=elevenlabs_response.language_probability
        )
        
    except Exception as e:
        print(f"❌ Enhanced transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Cleanup temp file if it exists
        if temp_file_path:
            background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Enhanced transcription failed: {error_detail}")

@router.post("/transcribe-from-s3", response_model=EnhancedTranscriptionResponse)
async def transcribe_video_from_s3(
    background_tasks: BackgroundTasks,
    s3_file_key: str = Form(...),
    s3_url: str = Form(...),
    patient_name: Optional[str] = Form(None),
    session_date: Optional[str] = Form(None),
    num_voces: int = Form(2, description="Number of speakers in the video for better transcription accuracy"),
    current_user: dict = Depends(get_current_user)
):
    """Transcribe a video stored in S3 - downloads from S3 and processes with ElevenLabs"""
    temp_file_path = None
    try:
        print(f"🔍 Starting S3 transcription for file: {s3_file_key}")
        print(f"👥 Number of speakers specified: {num_voces}")
        settings = get_settings()
        
        if not settings.elevenlabs_api_key:
            raise HTTPException(status_code=500, detail="ElevenLabs API key not configured")
        
        # Download video from S3
        print(f"📥 Downloading video from S3...")
        start_time = time.time()
        temp_file_path = await download_video_from_s3(s3_file_key, current_user)
        download_time = time.time() - start_time
        print(f"✅ Video downloaded in {download_time:.2f} seconds")
        
        print(f"📋 Patient: {patient_name}, Session Date: {session_date}")
        print(f"🔗 S3 URL: {s3_url}")
        print(f"🔑 S3 File Key: {s3_file_key}")
        
        # Transcribe with ElevenLabs (full response)
        print(f"🎤 Starting enhanced transcription with ElevenLabs (num_speakers={num_voces})...")
        transcription_start = time.time()
        elevenlabs_response = transcribe_video_with_elevenlabs_full(temp_file_path, settings.elevenlabs_api_key, num_voces)
        
        # Format as script with speaker diarization
        print("📝 Formatting transcript as script...")
        script_segments = format_transcript_as_script(elevenlabs_response)
        
        # Convert script segments to formatted text for database storage
        script_text = format_script_segments_as_text(script_segments)
        
        processing_time = time.time() - start_time
        print(f"✅ Complete transcription workflow completed in {processing_time:.2f} seconds")
        
        # Schedule cleanup
        background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        return EnhancedTranscriptionResponse(
            transcript=elevenlabs_response.text,
            script_segments=script_segments,
            script_text=script_text,
            video_url=s3_url,  # Return the S3 URL
            status="completed",
            processing_time=processing_time,
            language_code=elevenlabs_response.language_code,
            language_probability=elevenlabs_response.language_probability
        )
        
    except Exception as e:
        print(f"❌ S3 transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Cleanup temp file if it exists
        if temp_file_path:
            background_tasks.add_task(cleanup_temp_file, temp_file_path)
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"S3 transcription failed: {error_detail}")

@router.post("/create-with-speakers", response_model=Sesion)
async def create_sesion_with_speakers(
    sesion: SesionCreate, 
    supabase: Client = Depends(get_supabase_client)
):
    """Create a new session with num_speakers parameter (psicoterapia or psicodelica)"""
    try:
        sesion_data = sesion.model_dump()
        
        # Log the num_voces parameter for debugging
        num_voces = sesion_data.get('num_voces', 2)
        print(f"👥 Creating session with num_voces: {num_voces}")
        
        # Convert datetime to ISO string for database storage
        if 'fecha' in sesion_data and sesion_data['fecha']:
            if hasattr(sesion_data['fecha'], 'isoformat'):
                sesion_data['fecha'] = sesion_data['fecha'].isoformat()
        
        response = supabase.table("sesion").insert(sesion_data).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/", response_model=Sesion)
async def create_sesion(
    sesion: SesionCreate, 
    supabase: Client = Depends(get_supabase_client)
):
    """Create a new session - handles both custom and legacy session types"""
    try:
        sesion_data = sesion.model_dump()
        
        # Convert datetime to ISO string for database storage
        if 'fecha' in sesion_data and sesion_data['fecha']:
            if hasattr(sesion_data['fecha'], 'isoformat'):
                sesion_data['fecha'] = sesion_data['fecha'].isoformat()
        
        # Ensure we have a tipo_sesion_id - this is now required
        if not sesion_data.get('tipo_sesion_id'):
            raise HTTPException(status_code=400, detail="tipo_sesion_id is required")
        
        # Remove 'updated_at' if it exists, as the table doesn't have this column for inserts
        sesion_data.pop('updated_at', None)
        
        response = supabase.table("sesion").insert(sesion_data).execute()
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Helper function to get patient ID from user ID
async def get_patient_id_from_user_id(user_id: str, supabase: Client) -> str:
    """Get patient ID from user ID"""
    try:
        result = supabase.table("paciente").select("id").eq("user_id", user_id).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="Patient record not found for this user")
        return result.data[0]['id']
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error finding patient record: {str(e)}")

# Patient-specific session endpoints (MUST be before generic /{sesion_id} route)
@router.get("/paciente/mis-sesiones", response_model=List[Sesion])
async def get_patient_sessions(
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get all sessions for the current patient"""
    
    # Ensure only patients can access this endpoint
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own sessions."
        )
    
    try:
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Get all sessions for this patient, ordered by date (newest first)
        response = supabase.table("sesion").select("*").eq("paciente_id", patient_id).order("fecha", desc=True).execute()
        return response.data
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving patient sessions: {str(e)}")

@router.get("/paciente/sesion/{sesion_id}", response_model=Sesion)
async def get_patient_session_detail(
    sesion_id: str,
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Get detailed information for a specific session - only if it belongs to the current patient"""
    
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own sessions."
        )
    
    try:
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Get session only if it belongs to this patient
        response = supabase.table("sesion").select("*").eq("id", sesion_id).eq("paciente_id", patient_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Session not found or not accessible")
            
        return response.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving session details: {str(e)}")

@router.get("/paciente/sesion/{sesion_id}/download-video")
async def get_patient_video_download_url(
    sesion_id: str, 
    supabase: Client = Depends(get_supabase_client),
    current_user: dict = Depends(get_current_user)
):
    """Generate presigned download URL for session video - patient access"""
    
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only patients can access their own session videos."
        )
    
    try:
        settings = get_settings()
        
        # Get patient ID from user ID
        patient_id = await get_patient_id_from_user_id(current_user['id'], supabase)
        
        # Get session data - only if it belongs to this patient
        response = supabase.table("sesion").select("video_url, paciente_id").eq("id", sesion_id).eq("paciente_id", patient_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión no encontrada o no accesible")
        
        session_data = response.data[0]
        
        # Check if video exists
        video_url = session_data.get('video_url')
        if not video_url:
            raise HTTPException(status_code=404, detail="Esta sesión no tiene video")
        
        # Extract S3 file key from video URL
        s3_file_key = None
        if video_url.startswith('/aws-s3/files/'):
            # Extract file key from path: /aws-s3/files/therapist_id/patient_id/filename.mp4
            s3_file_key = video_url.replace('/aws-s3/files/', '')
        else:
            raise HTTPException(status_code=400, detail="Video no está almacenado en S3")
        
        # Validate S3 configuration
        if not settings.s3_bucket_name:
            raise HTTPException(status_code=500, detail="S3 bucket no configurado")
        
        if not settings.aws_access_key_id or not settings.aws_secret_access_key:
            raise HTTPException(status_code=500, detail="Credenciales AWS no configuradas")
        
        # Create S3 client
        s3_client = get_s3_client()
        
        # Generate presigned download URL (valid for 5 minutes)
        download_url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': settings.s3_bucket_name, 'Key': s3_file_key},
            ExpiresIn=300  # 5 minutes
        )
        
        # Extract filename from S3 key for download
        filename = s3_file_key.split('/')[-1] if '/' in s3_file_key else s3_file_key
        
        return {
            "download_url": download_url,
            "filename": filename,
            "expires_in": 300,
            "message": "URL de descarga generada exitosamente (válida por 5 minutos)"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error generating patient video download URL: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error interno del servidor: {str(e)}")

@router.get("/", response_model=List[Sesion])
async def read_sesiones(
    skip: int = 0, 
    limit: int = 100, 
    tipo_sesion_id: Optional[str] = Query(None, description="Filter by session type ID"),
    paciente_id: Optional[str] = Query(None, description="Filter by patient ID"),
    terapeuta_id: Optional[str] = Query(None, description="Filter by therapist ID"),
    supabase: Client = Depends(get_supabase_client)
):
    """Get all sessions with optional filters"""
    try:
        query = supabase.table("sesion").select("*")
        
        # Apply filters
        if tipo_sesion_id:
            query = query.eq("tipo_sesion_id", tipo_sesion_id)
        if paciente_id:
            query = query.eq("paciente_id", paciente_id)
        if terapeuta_id:
            query = query.eq("terapeuta_id", terapeuta_id)
        
        response = query.range(skip, skip + limit - 1).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{sesion_id}", response_model=Sesion)
async def read_sesion(sesion_id: str, supabase: Client = Depends(get_supabase_client)):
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
    paciente_id: str, 
    tipo_sesion_id: Optional[str] = Query(None, description="Filter by session type ID"),
    supabase: Client = Depends(get_supabase_client)
):
    """Get all sessions for a specific patient"""
    try:
        query = supabase.table("sesion").select("*").eq("paciente_id", paciente_id)
        
        if tipo_sesion_id:
            query = query.eq("tipo_sesion_id", tipo_sesion_id)
            
        response = query.order("fecha", desc=True).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/terapeuta/{terapeuta_id}", response_model=List[Sesion])
async def read_sesiones_by_terapeuta(
    terapeuta_id: str, 
    tipo_sesion_id: Optional[str] = Query(None, description="Filter by session type ID"),
    supabase: Client = Depends(get_supabase_client)
):
    """Get all sessions for a specific therapist"""
    try:
        query = supabase.table("sesion").select("*").eq("terapeuta_id", terapeuta_id)
        
        if tipo_sesion_id:
            query = query.eq("tipo_sesion_id", tipo_sesion_id)
            
        response = query.order("fecha", desc=True).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{sesion_id}", response_model=Sesion)
async def update_sesion(
    sesion_id: str, 
    sesion: SesionCreate, 
    supabase: Client = Depends(get_supabase_client)
):
    """Update an existing session"""
    try:
        sesion_data = sesion.model_dump()
        sesion_data.pop('updated_at', None)
        
        response = supabase.table("sesion").update(sesion_data).eq("id", sesion_id).execute()
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión not found")
        return response.data[0]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/{sesion_id}")
async def delete_sesion(
    sesion_id: str, 
    supabase: Client = Depends(get_supabase_client), 
    current_user: dict = Depends(get_current_user)
):
    """Delete a session and its S3 video if present"""
    try:
        # Fetch session to get S3 info before deleting
        session_result = supabase.table("sesion").select("*").eq("id", sesion_id).execute()
        if not session_result.data:
            raise HTTPException(status_code=404, detail="Session not found")
        session = session_result.data[0]
        video_url = session.get('video_url')
        s3_file_key = None
        if video_url and video_url.startswith('/aws-s3/files/'):
            s3_file_key = video_url.replace('/aws-s3/files/', '')

        # Delete session from DB
        result = supabase.table("sesion").delete().eq("id", sesion_id).execute()
        if not result.data:
            raise HTTPException(status_code=404, detail="Session not found")

        # Delete from S3 if file_key exists using direct S3 deletion
        if s3_file_key:
            from .aws_bucket import delete_s3_object_direct
            success = delete_s3_object_direct(s3_file_key, current_user["id"], current_user["role"])
            if success:
                print(f"Successfully deleted S3 video: {s3_file_key}")
            else:
                print(f"Failed to delete S3 video: {s3_file_key}")

        return {"message": "Session and video deleted successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting session: {str(e)}")

@router.post("/{sesion_id}/generar-analisis")
async def generate_session_analysis(sesion_id: str, supabase: Client = Depends(get_supabase_client)):
    """Generate AI analysis for a therapy session"""
    try:
        # Get session data
        response = supabase.table("sesion").select("*").eq("id", sesion_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión no encontrada")
        
        session_data = response.data[0]
        
        # Check if transcript exists
        if not session_data.get('transcripcion'):
            raise HTTPException(status_code=400, detail="No se puede generar análisis sin transcripción")
        
        # Import here to avoid circular imports
        from langgraph_agent import create_therapy_agent
        from config import get_settings
        
        settings = get_settings()
        
        # Create AI agent
        agent = create_therapy_agent(settings.openai_api_key)
        
        # Generate analysis
        analysis = await agent.analyze_session(session_data)
        
        # Update session with analysis
        update_response = supabase.table("sesion").update({
            "analisis_ia": analysis,
            "analisis_ia_paciente": analysis  # Initially populate patient version with same content
        }).eq("id", sesion_id).execute()
        
        if not update_response.data:
            raise HTTPException(status_code=500, detail="Error al guardar el análisis")
        
        return {"message": "Análisis generado exitosamente", "analisis": analysis}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error generating session analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error interno del servidor: {str(e)}")

@router.post("/{sesion_id}/start-background-analysis")
async def start_background_analysis(
    sesion_id: str, 
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Start background AI analysis for an existing session"""
    try:
        # Verify session exists and has transcript
        response = supabase.table("sesion").select("transcripcion, terapeuta_id").eq("id", sesion_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión no encontrada")
        
        session_data = response.data[0]
        
        # Verify user owns this session
        if session_data.get('terapeuta_id') != current_user['id']:
            raise HTTPException(status_code=403, detail="No autorizado para esta sesión")
        
        # Check if transcript exists
        if not session_data.get('transcripcion'):
            raise HTTPException(status_code=400, detail="No se puede generar análisis sin transcripción")
        
        # Start background analysis task
        task = analyze_existing_session.delay(sesion_id)
        
        return {
            "message": "Análisis iniciado en segundo plano", 
            "session_id": sesion_id,
            "task_id": task.id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error starting background analysis: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error interno del servidor: {str(e)}")

@router.get("/{sesion_id}/download-video")
async def get_video_download_url(
    sesion_id: str, 
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Generate presigned download URL for session video"""
    try:
        settings = get_settings()
        
        # Get session data
        response = supabase.table("sesion").select("video_url, terapeuta_id").eq("id", sesion_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión no encontrada")
        
        session_data = response.data[0]
        
        # Verify user owns this session
        if session_data.get('terapeuta_id') != current_user['id']:
            raise HTTPException(status_code=403, detail="No autorizado para esta sesión")
        
        # Check if video exists
        video_url = session_data.get('video_url')
        if not video_url:
            raise HTTPException(status_code=404, detail="Esta sesión no tiene video")
        
        # Extract S3 file key from video URL
        s3_file_key = None
        if video_url.startswith('/aws-s3/files/'):
            # Extract file key from path: /aws-s3/files/therapist_id/patient_id/filename.mp4
            s3_file_key = video_url.replace('/aws-s3/files/', '')
        else:
            raise HTTPException(status_code=400, detail="Video no está almacenado en S3")
        
        # Validate S3 configuration
        if not settings.s3_bucket_name:
            raise HTTPException(status_code=500, detail="S3 bucket no configurado")
        
        if not settings.aws_access_key_id or not settings.aws_secret_access_key:
            raise HTTPException(status_code=500, detail="Credenciales AWS no configuradas")
        
        # Create S3 client
        s3_client = get_s3_client()
        
        # Generate presigned download URL (valid for 5 minutes)
        download_url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': settings.s3_bucket_name, 'Key': s3_file_key},
            ExpiresIn=300  # 5 minutes
        )
        
        # Extract filename from S3 key for download
        filename = s3_file_key.split('/')[-1] if '/' in s3_file_key else s3_file_key
        
        return {
            "download_url": download_url,
            "filename": filename,
            "expires_in": 300,
            "message": "URL de descarga generada exitosamente (válida por 5 minutos)"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error generating download URL: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error interno del servidor: {str(e)}")

@router.get("/{sesion_id}/download-video-stream")
async def download_video_stream(
    sesion_id: str, 
    supabase: Client = Depends(get_supabase_client),
    current_user = Depends(get_current_user)
):
    """Stream video download through server (most secure - no public URLs)"""
    try:
        from fastapi.responses import StreamingResponse
        import io
        
        settings = get_settings()
        
        # Get session data
        response = supabase.table("sesion").select("video_url, terapeuta_id").eq("id", sesion_id).execute()
        
        if not response.data:
            raise HTTPException(status_code=404, detail="Sesión no encontrada")
        
        session_data = response.data[0]
        
        # Verify user owns this session
        if session_data.get('terapeuta_id') != current_user['id']:
            raise HTTPException(status_code=403, detail="No autorizado para esta sesión")
        
        # Check if video exists
        video_url = session_data.get('video_url')
        if not video_url:
            raise HTTPException(status_code=404, detail="Esta sesión no tiene video")
        
        # Extract S3 file key from video URL
        s3_file_key = None
        if video_url.startswith('/aws-s3/files/'):
            s3_file_key = video_url.replace('/aws-s3/files/', '')
        else:
            raise HTTPException(status_code=400, detail="Video no está almacenado en S3")
        
        # Create S3 client
        s3_client = get_s3_client()
        
        # Get object from S3
        s3_object = s3_client.get_object(Bucket=settings.s3_bucket_name, Key=s3_file_key)
        
        # Extract filename
        filename = s3_file_key.split('/')[-1] if '/' in s3_file_key else s3_file_key
        
        # Stream the file
        def generate():
            try:
                for chunk in s3_object['Body'].iter_chunks(chunk_size=8192):
                    yield chunk
            except Exception as e:
                print(f"Error streaming video: {str(e)}")
                raise
        
        # Return streaming response
        return StreamingResponse(
            generate(),
            media_type='video/mp4',
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"',
                'Content-Length': str(s3_object['ContentLength'])
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error streaming video: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error interno del servidor: {str(e)}")

@router.post("/create-default-session-types/{terapeuta_id}")
async def create_default_session_types(terapeuta_id: str, supabase: Client = Depends(get_supabase_client)):
    """Create default session types (psicoterapia, psicodelica) for a therapist if they don't exist"""
    try:
        default_types = [
            {
                'nombre': 'psicoterapia',
                'descripcion': 'Sesión de psicoterapia tradicional',
                'campos': []
            },
            {
                'nombre': 'psicodelica', 
                'descripcion': 'Sesión de terapia psicodélica',
                'campos': []
            }
        ]
        
        created_types = []
        
        for tipo_data in default_types:
            # Check if it already exists
            existing = supabase.table('tipo_sesion').select("id").eq('nombre', tipo_data['nombre']).eq('terapeuta_id', terapeuta_id).execute()
            
            if not existing.data:
                # Create it
                new_type = {
                    **tipo_data,
                    'terapeuta_id': terapeuta_id,
                    'activo': True
                }
                
                result = supabase.table('tipo_sesion').insert(new_type).execute()
                if result.data:
                    created_types.append(result.data[0])
        
        return {"message": f"Created {len(created_types)} default session types", "created_types": created_types}
        
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/transcribe-draft-video", response_model=EnhancedTranscriptionResponse)
async def transcribe_draft_video(
    background_tasks: BackgroundTasks,
    draft_id: str = Form(...),
    video_url: str = Form(...),
    file_id: str = Form(...),
    patient_name: Optional[str] = Form(None),
    session_date: Optional[str] = Form(None),
    num_voces: int = Form(2, description="Number of speakers in the video for better transcription accuracy")
):
    """Transcribe a video from Google Drive URL for a specific session draft"""
    try:
        print(f"🔍 Starting transcription for draft {draft_id} with video URL: {video_url}")
        print(f"👥 Number of speakers specified: {num_voces}")
        
        # Note: Since we can't download from Google Drive URL directly without proper auth,
        # this endpoint would need modification to work with actual Google Drive files
        # For now, we'll return a placeholder response
        
        # In a real implementation, you would:
        # 1. Download the video from Google Drive using the file_id
        # 2. Save it temporarily
        # 3. Process with ElevenLabs
        # 4. Update the draft with transcription results
        
        # Placeholder response for demonstration
        mock_response = EnhancedTranscriptionResponse(
            transcript="Transcripción de ejemplo para el draft " + draft_id,
            script_segments=[],
            script_text="",
            video_url=video_url,
            status="completed",
            processing_time=1.0,
            language_code="es",
            language_probability=0.95
        )
        
        print(f"✅ Mock transcription completed for draft {draft_id}")
        
        return mock_response
        
    except Exception as e:
        print(f"❌ Draft transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise HTTPException(status_code=500, detail=f"Draft transcription failed: {error_detail}")

