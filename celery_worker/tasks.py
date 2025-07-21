import tempfile
import time
import traceback
import os
import requests
import asyncio
from datetime import datetime
from typing import List
from elevenlabs.client import ElevenLabs
import boto3
from botocore.exceptions import ClientError
from moviepy.editor import VideoFileClip

from celery import current_task
from celery_worker.celery_app import celery_app
from shared.config.database import get_supabase_client
from shared.config.settings import get_settings
from shared.services.ai_service import create_therapy_agent
from shared.models.base import (
    EstadoBorradorSesion, 
    ElevenLabsResponse, 
    WordDetail, 
    ScriptSegment
)

settings = get_settings()
supabase = get_supabase_client()

# ================================
# SELF-CONTAINED HELPER FUNCTIONS
# ================================

def extract_audio_from_video(video_path: str) -> str:
    """Extract audio from video for transcription - much smaller file size"""
    try:
        print(f"🎵 Extracting audio from video: {video_path}")
        
        # Create audio output path
        audio_path = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
        audio_path.close()
        
        # Load video and extract audio
        video = VideoFileClip(video_path)
        audio = video.audio
        
        if audio is None:
            print(f"❌ No audio track found in video")
            video.close()
            return video_path
        
        # Extract audio to MP3
        audio.write_audiofile(audio_path.name, verbose=False, logger=None)
        video.close()
        audio.close()
        
        # Check audio file size
        audio_size = os.path.getsize(audio_path.name) / (1024 * 1024)  # MB
        print(f"✅ Audio extracted: {audio_size:.1f} MB")
        
        return audio_path.name
        
    except Exception as e:
        print(f"❌ Audio extraction error: {str(e)}")
        # Return original file if extraction fails
        return video_path

def transcribe_video_with_elevenlabs_full(file_path: str, api_key: str, num_speakers: int = 2) -> ElevenLabsResponse:
    """Transcribe video using ElevenLabs and return full response with diarization"""
    try:
        print(f"🔑 Initializing ElevenLabs client...")
        elevenlabs = ElevenLabs(api_key=api_key)
        
        # Extract audio for transcription (much smaller file)
        audio_path = extract_audio_from_video(file_path)
        use_audio = audio_path != file_path
        
        print(f"📂 Opening file: {audio_path}")
        with open(audio_path, 'rb') as audio_file:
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
        
        # Clean up audio file if it was created
        if use_audio:
            cleanup_temp_file(audio_path)
        
        return response
    except Exception as e:
        print(f"❌ ElevenLabs transcription error: {str(e)}")
        print(f"❌ Error type: {type(e).__name__}")
        print(f"❌ Full ElevenLabs traceback:")
        traceback.print_exc()
        
        # Clean up audio file if it was created
        if 'use_audio' in locals() and use_audio:
            cleanup_temp_file(audio_path)
        
        error_detail = str(e) if str(e) else f"Unknown {type(e).__name__} error occurred"
        raise Exception(f"Transcription failed: {error_detail}")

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

def cleanup_temp_file(file_path: str):
    """Clean up temporary file"""
    try:
        if os.path.exists(file_path):
            os.unlink(file_path)
            print(f"✅ Cleaned up temp file: {file_path}")
    except Exception as e:
        print(f"❌ Failed to cleanup temp file {file_path}: {str(e)}")

def download_video_from_s3(s3_file_key: str) -> str:
    """Download video from S3 and return temporary file path - synchronous version"""
    try:
        if not settings.s3_bucket_name:
            raise Exception("S3 bucket name not configured. Please set S3_BUCKET_NAME environment variable")
        
        if not settings.aws_access_key_id or not settings.aws_secret_access_key:
            raise Exception("AWS credentials not configured. Please set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY environment variables")
        
        # Create S3 client directly
        s3_client = boto3.client(
            's3',
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            region_name=settings.aws_region or 'us-east-1'
        )
        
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
        raise Exception(f"Failed to download video from S3: {str(e)}")

# ================================
# TASK HELPER FUNCTIONS
# ================================

def update_draft_progress(draft_id: str, estado: str, progreso: int, trabajo_actual: str, mensaje_error: str = None, **video_info_updates):
    """Helper function to update draft progress in database"""
    try:
        update_data = {
            "estado": estado,
            "progreso_general": progreso,
            "trabajo_actual": trabajo_actual,
            "updated_at": datetime.utcnow().isoformat()
        }
        
        if mensaje_error:
            update_data["mensaje_error"] = mensaje_error
            
        # Update video info if provided
        if video_info_updates:
            # Get current video info
            result = supabase.table("sesion_borrador_temporal").select("archivo_video_info").eq("id", draft_id).execute()
            if result.data:
                current_video_info = result.data[0].get("archivo_video_info", {})
                current_video_info.update(video_info_updates)
                update_data["archivo_video_info"] = current_video_info
        
        supabase.table("sesion_borrador_temporal").update(update_data).eq("id", draft_id).execute()
        
    except Exception as e:
        print(f"Error updating draft progress: {str(e)}")

# ================================
# CELERY TASKS
# ================================

@celery_app.task(bind=True, max_retries=2)
def transcribe_video(self, draft_id: str, s3_file_key: str, s3_url: str, num_voces: int = 2):
    """Background task for video transcription using ElevenLabs"""
    temp_file_path = None
    try:
        # Update status to transcribing
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.transcribiendo.value, 
            10, 
            "Descargando video desde S3..."
        )
        
        print(f"🎤 Starting transcription task for draft {draft_id}")
        print(f"📁 S3 file: {s3_file_key}, Speakers: {num_voces}")
        
        # Download video from S3
        temp_file_path = download_video_from_s3(s3_file_key)
        
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.transcribiendo.value, 
            30, 
            f"Transcribiendo audio con {num_voces} voces..."
        )
        
        # Transcribe with ElevenLabs
        start_time = time.time()
        elevenlabs_response = transcribe_video_with_elevenlabs_full(
            temp_file_path, 
            settings.elevenlabs_api_key, 
            num_voces
        )
        
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.transcribiendo.value, 
            70, 
            "Formateando transcripción..."
        )
        
        # Format as script with speaker diarization
        script_segments = format_transcript_as_script(elevenlabs_response)
        script_text = format_script_segments_as_text(script_segments)
        
        processing_time = time.time() - start_time
        
        # Update draft with transcription results
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.borrador.value,  # Back to draft state 
            100, 
            "Transcripción completada",
            transcript=elevenlabs_response.text,
            script_text=script_text
        )
        
        print(f"✅ Transcription completed for draft {draft_id} in {processing_time:.2f}s")
        
        return {
            "draft_id": draft_id,
            "status": "completed",
            "transcript_length": len(elevenlabs_response.text),
            "processing_time": processing_time
        }
        
    except Exception as e:
        error_msg = f"Error en transcripción: {str(e)}"
        print(f"❌ Transcription error for draft {draft_id}: {error_msg}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Update draft with error
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.fallido.value, 
            0, 
            "Transcripción fallida", 
            mensaje_error=error_msg
        )
        
        # Retry logic
        if self.request.retries < self.max_retries:
            print(f"🔄 Retrying transcription task (attempt {self.request.retries + 1})")
            raise self.retry(countdown=60 * (2 ** self.request.retries))  # Exponential backoff
        
        raise e
        
    finally:
        # Cleanup temp file
        if temp_file_path:
            cleanup_temp_file(temp_file_path)

@celery_app.task(bind=True, max_retries=2) 
def analyze_session(self, draft_id: str):
    """Background task for AI session analysis"""
    try:
        print(f"🤖 Starting AI analysis task for draft {draft_id}")
        
        # Get draft data including transcript
        result = supabase.table("sesion_borrador_temporal").select("*").eq("id", draft_id).execute()
        
        if not result.data:
            raise Exception(f"Draft {draft_id} not found")
            
        draft_data = result.data[0]
        video_info = draft_data.get('archivo_video_info', {})
        transcript = video_info.get('transcript')
        
        if not transcript:
            raise Exception("No transcript available for analysis")
            
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.procesando.value, 
            20, 
            "Inicializando agente de IA..."
        )
        
        # Create AI agent
        agent = create_therapy_agent(settings.openai_api_key)
        
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.procesando.value, 
            50, 
            "Generando análisis de IA..."
        )
        
        # Prepare session data for analysis
        datos_sesion = draft_data.get('datos_sesion', {})
        session_data = {
            "transcripcion": transcript,
            "tipo_sesion": datos_sesion.get('tipo_sesion_id', ''),
            "numero_sesion": datos_sesion.get('numero_sesion'),
            "fecha": datos_sesion.get('fecha'),
            "notas": datos_sesion.get('notas', ''),
            "temas_importantes": datos_sesion.get('temas_importantes', ''),
            "intencion": datos_sesion.get('intencion', ''),
            "observaciones": datos_sesion.get('observaciones', '')
        }
        
        # Generate analysis
        start_time = time.time()
        # Run async function in sync context
        analysis = asyncio.run(agent.analyze_session(session_data))
        processing_time = time.time() - start_time
        
        # Update draft with analysis results
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.borrador.value,  # Back to draft state
            100, 
            "Análisis de IA completado",
            analisis_ia=analysis,
            analisis_ia_paciente=analysis  # Initially populate patient version with same content
        )
        
        print(f"✅ AI analysis completed for draft {draft_id} in {processing_time:.2f}s")
        
        return {
            "draft_id": draft_id,
            "status": "completed",
            "analysis_length": len(analysis),
            "processing_time": processing_time
        }
        
    except Exception as e:
        error_msg = f"Error en análisis de IA: {str(e)}"
        print(f"❌ AI analysis error for draft {draft_id}: {error_msg}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Update draft with error
        update_draft_progress(
            draft_id, 
            EstadoBorradorSesion.fallido.value, 
            0, 
            "Análisis de IA fallido", 
            mensaje_error=error_msg
        )
        
        # Retry logic
        if self.request.retries < self.max_retries:
            print(f"🔄 Retrying AI analysis task (attempt {self.request.retries + 1})")
            raise self.retry(countdown=60 * (2 ** self.request.retries))  # Exponential backoff
        
        raise e 

@celery_app.task(bind=True, max_retries=2)
def analyze_existing_session(self, session_id: str):
    """Background task for AI analysis of existing sessions"""
    try:
        print(f"🤖 Starting AI analysis task for session {session_id}")
        
        # Get session data
        result = supabase.table("sesion").select("*").eq("id", session_id).execute()
        
        if not result.data:
            raise Exception(f"Session {session_id} not found")
            
        session_data = result.data[0]
        
        # Check if transcript exists
        if not session_data.get('transcripcion'):
            raise Exception("No transcript available for analysis")
        
        # Create AI agent
        agent = create_therapy_agent(settings.openai_api_key)
        
        # Generate analysis
        start_time = time.time()
        analysis = asyncio.run(agent.analyze_session(session_data))
        processing_time = time.time() - start_time
        
        # Update session with analysis
        supabase.table("sesion").update({
            "analisis_ia": analysis,
            "analisis_ia_paciente": analysis  # Initially populate patient version with same content
        }).eq("id", session_id).execute()
        
        print(f"✅ AI analysis completed for session {session_id} in {processing_time:.2f}s")
        
        return {
            "session_id": session_id,
            "status": "completed",
            "analysis_length": len(analysis),
            "processing_time": processing_time
        }
        
    except Exception as e:
        error_msg = f"Error en análisis de IA: {str(e)}"
        print(f"❌ AI analysis error for session {session_id}: {error_msg}")
        print(f"❌ Full traceback:")
        traceback.print_exc()
        
        # Retry logic
        if self.request.retries < self.max_retries:
            print(f"🔄 Retrying AI analysis task (attempt {self.request.retries + 1})")
            raise self.retry(countdown=60 * (2 ** self.request.retries))
        
        raise e 