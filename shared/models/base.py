from pydantic import BaseModel, EmailStr, validator, field_validator
from typing import Optional, List, Literal
from datetime import datetime, timedelta
from enum import Enum
import secrets
import string

# Session types are now dynamic from the database
# Legacy enum kept for backward compatibility
class TipoSesion(str, Enum):
    psicoterapia = "psicoterapia"
    psicodelica = "psicodelica"

# New models for flexible session types
class CampoSesion(BaseModel):
    nombre: str
    tipo: str  # "text", "textarea", "number", "select", "checkbox"
    requerido: bool = True
    opciones: Optional[List[str]] = None  # For select fields
    placeholder: Optional[str] = None

class TipoSesionCustom(BaseModel):
    id: str
    nombre: str
    descripcion: Optional[str] = None
    terapeuta_id: str
    campos: List[CampoSesion] = []
    activo: bool = True
    fecha_creacion: datetime
    fecha_actualizacion: datetime

class PacienteBase(BaseModel):
    user_id: str  # Foreign key to users table
    telefono: Optional[str] = None  # Patient phone number
    whatsapp_mensajeria_consentimiento: Optional[bool] = False  # Consent to receive WhatsApp messages
    fecha_nacimiento: Optional[str] = None  # Patient birth date
    fecha_ingreso: Optional[str] = None  # When they started therapy
    estado_terapia: Optional[str] = "activo"  # 'activo', 'pausado', 'completado', 'inactivo'
    notas_terapeuticas: Optional[str] = None  # Private therapist notes
    objetivos_terapia: Optional[str] = None  # Therapy goals
    plan_tratamiento: Optional[str] = None  # Treatment plan
    total_sesiones: Optional[int] = 0  # Total number of sessions
    ultima_sesion: Optional[str] = None  # Date of last session
    proxima_cita: Optional[str] = None  # Next appointment date

class PacienteCreate(PacienteBase):
    pass

class Paciente(PacienteBase):
    id: str
    fecha_creacion: datetime

    class Config:
        from_attributes = True

# New unified patient creation model
class UnifiedPatientCreate(BaseModel):
    # Required fields for patient creation
    email: EmailStr  # Will be used for patient login
    telefono_paciente: str  # Required phone number
    
    # Patient personal information (will go to users table)
    nombre: str
    apellido: str
    edad: Optional[int] = None
    estado_civil: Optional[str] = None
    profesion_ocupacion: Optional[str] = None
    nivel_escolaridad: Optional[str] = None
    ha_hecho_terapia: Optional[bool] = None
    ha_hecho_psicodelicos: Optional[bool] = None
    ha_hecho_constelaciones: Optional[bool] = None
    propuesta_terapia: Optional[str] = None
    tipo_servicio: Optional[str] = None
    telefono: Optional[str] = None  # Patient phone number for paciente table
    whatsapp_mensajeria_consentimiento: Optional[bool] = False  # Consent to receive WhatsApp messages
    fecha_nacimiento: Optional[str] = None  # Patient birth date
    
    # Therapy-specific information (will go to paciente table)
    fecha_ingreso: Optional[str] = None
    estado_terapia: Optional[str] = "activo"
    notas_terapeuticas: Optional[str] = None
    objetivos_terapia: Optional[str] = None
    plan_tratamiento: Optional[str] = None

    @validator('fecha_nacimiento', pre=True)
    def validate_fecha_nacimiento(cls, v):
        if v is None or (isinstance(v, str) and v.strip() == ""):
            return None
        return v

# Response model for patient creation with login credentials
class PatientCreationResponse(BaseModel):
    patient_id: str
    user_id: str
    email: str
    temporary_password: str
    message: str

# Combined patient data for frontend display
class UnifiedPatientDisplay(BaseModel):
    # Patient record info
    id: str  # paciente.id
    fecha_creacion: datetime
    
    # User info
    user_id: str
    email: str
    
    # Personal information from users table
    nombre: str
    apellido: str
    edad: Optional[int] = None
    estado_civil: Optional[str] = None
    profesion_ocupacion: Optional[str] = None
    nivel_escolaridad: Optional[str] = None
    ha_hecho_terapia: Optional[bool] = None
    ha_hecho_psicodelicos: Optional[bool] = None
    ha_hecho_constelaciones: Optional[bool] = None
    propuesta_terapia: Optional[str] = None
    tipo_servicio: Optional[str] = None
    telefono_paciente: Optional[str] = None
    
    # Personal information from paciente table
    telefono: Optional[str] = None  # Patient phone number
    whatsapp_mensajeria_consentimiento: Optional[bool] = None
    fecha_nacimiento: Optional[str] = None  # Patient birth date
    
    # Therapy-specific information from paciente table
    fecha_ingreso: Optional[str] = None
    estado_terapia: Optional[str] = None
    notas_terapeuticas: Optional[str] = None
    objetivos_terapia: Optional[str] = None
    plan_tratamiento: Optional[str] = None
    total_sesiones: Optional[int] = 0
    total_tiempo_minutos: Optional[int] = 0
    ultima_sesion: Optional[str] = None
    proxima_cita: Optional[str] = None

    class Config:
        from_attributes = True

class SesionBase(BaseModel):
    # New required field for session types
    tipo_sesion_id: str  # Foreign key to tipo_sesion table
    paciente_id: str
    terapeuta_id: str
    fecha: str
    numero_sesion: Optional[int] = None  # Now optional - assigned by database
    video_url: Optional[str] = None
    transcripcion: Optional[str] = None
    num_voces: Optional[int] = 2  # Number of speakers in the video for transcription
    analisis_ia: Optional[str] = None  # AI-generated session analysis
    analisis_ia_paciente: Optional[str] = None  # Patient-friendly version of AI analysis
    duracion_minutos: Optional[int] = None  # Session duration in minutes
    
    # Dynamic fields for custom session types (stored as JSON)
    campos_datos: Optional[dict] = {}  # Dynamic data based on session type fields
    
    # Legacy fields for backward compatibility with existing data
    notas: Optional[str] = None
    temas_importantes: Optional[str] = None
    intencion: Optional[str] = None
    observaciones: Optional[str] = None

class SesionCreate(SesionBase):
    pass

class Sesion(SesionBase):
    id: str  # Changed to UUID
    created_at: datetime

    class Config:
        from_attributes = True

class EjercicioBase(BaseModel):
    titulo: str
    descripcion: Optional[str] = None
    categoria: Optional[str] = None
    archivo_url: Optional[List[str]] = None  # Changed to List[str] for multiple files
    terapeuta_id: Optional[str] = None  # Added: Link to User ID of the therapist

class EjercicioCreate(EjercicioBase):
    pass

class Ejercicio(EjercicioBase):
    id: int
    fecha_creacion: datetime

    class Config:
        from_attributes = True

class ModuloBase(BaseModel):
    titulo: str
    descripcion: Optional[str] = None
    terapeuta_id: Optional[str] = None  # Added: Link to User ID of the therapist

class ModuloCreate(ModuloBase):
    pass

class Modulo(ModuloBase):
    id: int
    fecha_creacion: datetime

    class Config:
        from_attributes = True

class PacienteEjercicioBase(BaseModel):
    paciente_id: str
    ejercicio_id: int

class PacienteEjercicioCreate(PacienteEjercicioBase):
    pass

class PacienteEjercicio(PacienteEjercicioBase):
    asignado_en: datetime
    completado: Optional[bool] = False
    fecha_completado: Optional[datetime] = None
    notas_paciente: Optional[str] = None

    class Config:
        from_attributes = True

# New models for completion tracking
class ExerciseCompletionUpdate(BaseModel):
    completado: bool
    notas_paciente: Optional[str] = None

class ModuleProgress(BaseModel):
    modulo_id: int
    modulo_titulo: str
    total_ejercicios: int
    ejercicios_completados: int
    porcentaje_progreso: float
    ejercicios: Optional[List[dict]] = None

class PatientProgress(BaseModel):
    total_ejercicios_asignados: int
    total_ejercicios_completados: int
    porcentaje_total: float
    modulos_progreso: List[ModuleProgress]

class PacienteModuloBase(BaseModel):
    paciente_id: str
    modulo_id: int

class PacienteModuloCreate(PacienteModuloBase):
    pass

class PacienteModulo(PacienteModuloBase):
    asignado_en: datetime

    class Config:
        from_attributes = True

class ModuloEjercicioBase(BaseModel):
    modulo_id: int
    ejercicio_id: int
    orden: Optional[int] = None

class ModuloEjercicioCreate(ModuloEjercicioBase):
    pass

class ModuloEjercicio(ModuloEjercicioBase):
    class Config:
        from_attributes = True

class UserBase(BaseModel):
    email: EmailStr
    name: str
    google_id: Optional[str] = None  # Made optional for patient accounts
    role: str  # 'terapeuta' or 'paciente'
    contrasenia: Optional[str] = None
    avatar_url: Optional[str] = None  # Profile picture URL from Google
    
    # Therapist-specific fields
    especialidad: Optional[str] = None
    licencia: Optional[str] = None
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    biografia: Optional[str] = None
    estudios: Optional[List[dict]] = []
    certificaciones: Optional[List[dict]] = []
    
    # Patient-specific fields (moved from paciente table)
    edad: Optional[int] = None
    estado_civil: Optional[str] = None
    profesion_ocupacion: Optional[str] = None
    nivel_escolaridad: Optional[str] = None
    ha_hecho_terapia: Optional[bool] = None
    ha_hecho_psicodelicos: Optional[bool] = None
    ha_hecho_constelaciones: Optional[bool] = None
    propuesta_terapia: Optional[str] = None
    tipo_servicio: Optional[str] = None
    telefono_paciente: Optional[str] = None  # Patient phone number

class UserCreate(UserBase):
    pass

class User(UserBase):
    id: str
    created_at: datetime

    class Config:
        from_attributes = True

class UserProfileUpdate(BaseModel):
    especialidad: Optional[str] = None
    licencia: Optional[str] = None
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    biografia: Optional[str] = None
    estudios: Optional[List[dict]] = None
    certificaciones: Optional[List[dict]] = None

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_password: Optional[bool] = None

class TokenData(BaseModel):
    email: Optional[str] = None

class TerapeutaProfileBase(BaseModel):
    user_id: str
    especialidad: str
    licencia: str
    telefono: str
    direccion: str
    biografia: str
    estudios: List[dict]
    certificaciones: List[dict]

class TerapeutaProfileCreate(TerapeutaProfileBase):
    pass

class TerapeutaProfile(TerapeutaProfileBase):
    id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

# Transcription models
class TranscriptionRequest(BaseModel):
    video_url: str

class TranscriptionResponse(BaseModel):
    transcript: str
    video_url: str
    status: str
    processing_time: Optional[float] = None

# Video upload models
class VideoUploadResponse(BaseModel):
    video_url: str
    file_id: str
    transcript: Optional[str] = None
    status: str
    processing_time: Optional[float] = None

class FileTranscriptionRequest(BaseModel):
    pass  # File will be in the request as multipart/form-data

class TranscribeWithDriveUrlResponse(BaseModel):
    transcript: str
    video_url: str  # The S3 URL passed from frontend
    status: str
    processing_time: Optional[float] = None

# Enhanced models for diarization support
class WordDetail(BaseModel):
    text: str
    type: str  # "word" or "punctuation"
    logprob: Optional[float] = None
    start: float  # Start time in seconds
    end: float    # End time in seconds
    speaker_id: Optional[str] = None

class ElevenLabsResponse(BaseModel):
    language_code: str
    language_probability: float
    text: str
    words: List[WordDetail]

class ScriptSegment(BaseModel):
    speaker_id: str
    speaker_label: str  # "Speaker 1", "Speaker 2", etc.
    start_time: str     # Formatted time like "00:05"
    end_time: str       # Formatted time like "00:10" 
    text: str

class EnhancedTranscriptionResponse(BaseModel):
    transcript: str              # Plain text transcript
    script_text: str             # Formatted script text with speakers for database storage
    script_segments: List[ScriptSegment]  # Script format with speakers
    video_url: str
    status: str
    processing_time: Optional[float] = None
    language_code: Optional[str] = None
    language_probability: Optional[float] = None

# =====================================================
# MODELOS PARA CONVERSACIONES DE IA (Añadido)
# =====================================================

class ConversacionIABase(BaseModel):
    usuario_id: str
    tipo_conversacion: str  # "general" o "paciente_especifico"
    paciente_id: Optional[str] = None
    titulo: Optional[str] = None
    ultimo_mensaje_en: datetime

class ConversacionIACreate(ConversacionIABase):
    pass

class ConversacionIA(ConversacionIABase):
    id: int
    creado_en: datetime
    
    class Config:
        from_attributes = True

class MensajeIABase(BaseModel):
    conversacion_id: int
    contenido: str
    rol: str  # "usuario" o "asistente"
    marca_tiempo: datetime

class MensajeIACreate(MensajeIABase):
    pass

class MensajeIA(MensajeIABase):
    id: int
    
    class Config:
        from_attributes = True

class ConversacionIAConMensajes(ConversacionIA):
    mensajes: List[MensajeIA] = [] 

class InvitationBase(BaseModel):
    email: Optional[EmailStr] = None
    phone_number: Optional[str] = None
    
    def model_post_init(self, __context):
        # At least one of email or phone_number must be provided
        if not self.email and not self.phone_number:
            raise ValueError('Either email or phone_number must be provided')

class InvitationCreate(InvitationBase):
    pass

class Invitation(InvitationBase):
    id: str
    invitation_token: str
    status: str
    created_at: datetime
    expires_at: datetime
    used_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class InvitationResponse(BaseModel):
    id: str
    email: str
    status: str
    created_at: datetime
    expires_at: datetime
    message: str

class InvitedPatientRegistration(BaseModel):
    invitation_token: str
    # Patient personal information
    nombre: str
    apellido: str
    telefono: str
    email: Optional[str] = None  # For WhatsApp invitations
    whatsapp_mensajeria_consentimiento: Optional[bool] = False
    edad: Optional[int] = None
    fecha_nacimiento: Optional[str] = None
    estado_civil: Optional[str] = None
    profesion_ocupacion: Optional[str] = None
    nivel_escolaridad: Optional[str] = None
    ha_hecho_terapia: Optional[bool] = None
    ha_hecho_psicodelicos: Optional[bool] = None
    ha_hecho_constelaciones: Optional[bool] = None
    propuesta_terapia: Optional[str] = None
    tipo_servicio: Optional[str] = None
    # Password for account
    password: str

class ValidateInvitationResponse(BaseModel):
    valid: bool
    email: str
    phone_number: Optional[str] = ""
    therapist_name: str 

# ======================================
# SESSION DRAFT MODELS (Asynchronous Processing)
# ======================================

class DatosSesionBorrador(BaseModel):
    """Data model for the datos_sesion JSONB field in sesion_borrador_temporal"""
    titulo: str
    descripcion: Optional[str] = ""
    tipo_sesion_id: str
    fecha: str
    numero_sesion: Optional[int] = None  # Now optional - assigned by database
    num_voces: Optional[int] = 2
    notas: Optional[str] = ""
    temas_importantes: Optional[str] = ""
    intencion: Optional[str] = ""
    observaciones: Optional[str] = ""
    campos_datos: Optional[dict] = {}

class ArchivoVideoInfo(BaseModel):
    """Model for video file information in session drafts - updated for resumable uploads"""
    video_url: Optional[str] = None
    upload_progress: Optional[int] = 0
    upload_url: Optional[str] = None  # Resumable upload URL
    total_bytes: Optional[int] = None
    uploaded_bytes: Optional[int] = 0
    estado_upload: Optional[str] = "borrador"  # 'iniciando', 'subiendo', 'completado', 'fallido'
    file_id: Optional[str] = None
    file_name: Optional[str] = None
    # New fields for transcript and analysis
    transcript: Optional[str] = None  # Generated transcript
    script_text: Optional[str] = None  # Formatted script with speaker diarization
    analisis_ia: Optional[str] = None  # AI-generated analysis
    analisis_ia_paciente: Optional[str] = None  # Patient-friendly version of AI analysis

class SesionBorradorCreate(BaseModel):
    """Model for creating a new session draft"""
    paciente_id: str
    datos_sesion: DatosSesionBorrador
    archivo_video_info: Optional[ArchivoVideoInfo] = None

class SesionBorradorUpdate(BaseModel):
    """Model for updating an existing session draft"""
    datos_sesion: DatosSesionBorrador
    archivo_video_info: Optional[ArchivoVideoInfo] = None

class SesionBorradorResponse(BaseModel):
    """Response model for session draft operations"""
    id: str
    terapeuta_id: str
    paciente_id: str
    datos_sesion: dict
    archivo_video_info: Optional[dict] = None
    estado: str
    progreso_general: int
    trabajo_actual: Optional[str] = None
    mensaje_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    
    # Flattened fields for easier frontend access
    titulo: Optional[str] = None
    descripcion: Optional[str] = None
    tipo_sesion_id: Optional[str] = None
    fecha: Optional[str] = None
    numero_sesion: Optional[int] = None
    num_voces: Optional[int] = None
    notas: Optional[str] = None
    temas_importantes: Optional[str] = None
    intencion: Optional[str] = None
    observaciones: Optional[str] = None
    campos_datos: Optional[dict] = None

    class Config:
        from_attributes = True

class ProgresoResponse(BaseModel):
    """Response model for draft progress polling"""
    draft_id: str
    estado: str
    progreso: int
    mensaje_error: Optional[str] = None
    trabajo_actual: Optional[str] = None
    archivo_video_info: Optional[dict] = None  # Video upload information
    
    # Include draft data for convenience
    titulo: Optional[str] = None
    descripcion: Optional[str] = None
    tipo_sesion_id: Optional[str] = None
    fecha: Optional[str] = None
    numero_sesion: Optional[int] = None
    num_voces: Optional[int] = None
    notas: Optional[str] = None
    temas_importantes: Optional[str] = None
    intencion: Optional[str] = None
    observaciones: Optional[str] = None
    campos_datos: Optional[dict] = None
    created_at: Optional[datetime] = None

class BorradorListResponse(BaseModel):
    """Response model for listing drafts"""
    borradores: List[ProgresoResponse]
    total: int

# State enums for better type safety
class EstadoBorradorSesion(str, Enum):
    borrador = "borrador"
    procesando = "procesando"
    subiendo_video = "subiendo_video"
    transcribiendo = "transcribiendo"
    guardando = "guardando"
    completado = "completado"
    fallido = "fallido"
    cancelado = "cancelado"

class TaskStartResponse(BaseModel):
    """Response model for starting background tasks"""
    message: str
    draft_id: str
    task_id: Optional[str] = None
    job_id: Optional[str] = None

class PasswordResetRequest(BaseModel):
    email: str

class PasswordResetBody(BaseModel):
    token: str
    new_password: str

class ChangePasswordBody(BaseModel):
    old_password: Optional[str] = None
    new_password: str