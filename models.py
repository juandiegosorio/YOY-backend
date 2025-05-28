from pydantic import BaseModel, EmailStr, validator
from typing import Optional, List, Literal
from datetime import datetime
from enum import Enum

# Define the session type enum
class TipoSesion(str, Enum):
    psicoterapia = "psicoterapia"
    psicodelica = "psicodelica"

class PacienteBase(BaseModel):
    nombre: str
    apellido: str
    edad: int
    estado_civil: str
    profesion_ocupacion: str
    nivel_escolaridad: str
    ha_hecho_terapia: bool
    ha_hecho_psicodelicos: Optional[bool] = None
    ha_hecho_constelaciones: Optional[bool] = None
    propuesta_terapia: str
    tipo_servicio: str
    terapeuta_id: Optional[str] = None # Added: Link to User ID of the therapist

class PacienteCreate(PacienteBase):
    pass

class Paciente(PacienteBase):
    id: int
    fecha_creacion: datetime

    class Config:
        from_attributes = True
class SesionBase(BaseModel):
    tipo_sesion: TipoSesion
    paciente_id: int
    terapeuta_id: str
    fecha: str
    numero_sesion: int
    video_url: Optional[str] = None
    
    # Psicoterapia specific fields
    notas: Optional[str] = None
    temas_importantes: Optional[str] = None
    
    # Psicodelica specific fields
    intencion: Optional[str] = None
    tipo_medicina: Optional[str] = None
    cantidad: Optional[float] = None
    observaciones: Optional[str] = None

    @validator('notas')
    def validate_psicoterapia_notas(cls, v, values):
        if values.get('tipo_sesion') == TipoSesion.psicoterapia and not v:
            raise ValueError('notas is required for psicoterapia sessions')
        return v

    @validator('intencion')
    def validate_psicodelica_intencion(cls, v, values):
        if values.get('tipo_sesion') == TipoSesion.psicodelica and not v:
            raise ValueError('intencion is required for psicodelica sessions')
        return v

    @validator('tipo_medicina')
    def validate_psicodelica_medicina(cls, v, values):
        if values.get('tipo_sesion') == TipoSesion.psicodelica and not v:
            raise ValueError('tipo_medicina is required for psicodelica sessions')
        return v

class SesionCreate(SesionBase):
    pass

class Sesion(SesionBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

class EjercicioBase(BaseModel):
    titulo: str
    descripcion: Optional[str] = None
    categoria: Optional[str] = None
    archivo_url: Optional[str] = None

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

class ModuloCreate(ModuloBase):
    pass

class Modulo(ModuloBase):
    id: int
    fecha_creacion: datetime

    class Config:
        from_attributes = True

class PacienteEjercicioBase(BaseModel):
    paciente_id: int
    ejercicio_id: int

class PacienteEjercicioCreate(PacienteEjercicioBase):
    pass

class PacienteEjercicio(PacienteEjercicioBase):
    asignado_en: datetime

    class Config:
        from_attributes = True

class PacienteModuloBase(BaseModel):
    paciente_id: int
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
    google_id: str
    role: str  # 'terapeuta' or 'paciente'
    contrasenia:Optional[str] = None
    especialidad: Optional[str] = None
    licencia: Optional[str] = None
    telefono: Optional[str] = None
    direccion: Optional[str] = None
    biografia: Optional[str] = None
    estudios: Optional[List[dict]] = []
    certificaciones: Optional[List[dict]] = []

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