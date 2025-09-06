from pydantic_settings import BaseSettings
from functools import lru_cache
import os
from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    supabase_url: str = os.getenv("SUPABASE_URL")
    supabase_key: str = os.getenv("SUPABASE_KEY")
    jwt_secret_key: str = os.getenv("JWT_SECRET_KEY")
    google_client_id: str = os.getenv("GOOGLE_CLIENT_ID")
    elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY")
    openai_api_key: str = os.getenv("OPENAI_API_KEY")
    
    # Add the missing encryption_key field
    encryption_key: str = os.getenv("ENCRYPTION_KEY", "")
    
    # Upload settings
    upload_temp_dir: str = "temp_uploads"
    
    # Celery settings
    celery_broker_url: str = os.getenv("CELERY_BROKER_URL", "sqs://")
    
    # Email settings for invitations
    smtp_server: str = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_username: str = os.getenv("SMTP_USERNAME", "")
    smtp_from_email: str = os.getenv("SMTP_FROM_EMAIL", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from_name: str = os.getenv("SMTP_FROM_NAME", "YOY Platform")
    frontend_url: str = os.getenv("FRONTEND_URL", "https://www.yoy.com.co")
    
    # AWS S3 settings
    aws_access_key_id: str = os.getenv("AWS_ACCESS_KEY_ID", "")
    aws_secret_access_key: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
    aws_region: str = os.getenv("AWS_REGION", "us-east-2")
    s3_bucket_name: str = os.getenv("S3_BUCKET_NAME", "")
    s3_exercises_bucket_name: str = os.getenv("S3_EXERCISES_BUCKET_NAME", "")
    s3_presigned_url_expiration: int = int(os.getenv("S3_PRESIGNED_URL_EXPIRATION", "3600"))
    whatsapp_permanent_token: str = os.getenv("WHATSAPP_PERMANENT_TOKEN", os.getenv("WHATSAPP_TOKEN", ""))
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    whatsapp_app_secret: str = os.getenv("WHATSAPP_APP_SECRET", "")
    whatsapp_verify_token: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
    whatsapp_template_name: str = os.getenv("WHATSAPP_TEMPLATE_NAME", "recuento_y_valor_sesiones")
    whatsapp_first_message_template_name: str = os.getenv("WHATSAPP_FIRST_MESSAGE_TEMPLATE_NAME", "")
    whatsapp_invitation_template: str = os.getenv("WHATSAPP_INVITATION_TEMPLATE", "")
    whatsapp_language_code: str = os.getenv("WHATSAPP_LANGUAGE_CODE", "es_CO")
    whatsapp_send_hour_utc: int = int(os.getenv("WHATSAPP_SEND_HOUR_UTC", "20"))
    whatsapp_send_minute_utc: int = int(os.getenv("WHATSAPP_SEND_MINUTE_UTC", "0"))
    # WhatsApp first message template components
    direccion_presencial: str = os.getenv("DIRECCION_PRESENCIAL", "")
    entidad_bancaria: str = os.getenv("ENTIDAD_BANCARIA", "")
    numero_de_referencia: str = os.getenv("NUMERO_DE_REFERENCIA", "")
    documento_de_identidad: str = os.getenv("DOCUMENTO_DE_IDENTIDAD", "")
    celular_asociado: str = os.getenv("CELULAR_ASOCIADO", "")
    llave_transaccional: str = os.getenv("LLAVE_TRANSACCIONAL", "")
    llave_breve: str = os.getenv("LLAVE_BREVE", "")
    numero_celular: str = os.getenv("NUMERO_CELULAR", "")
    class Config:
        env_file = ".env"

@lru_cache()
def get_settings():
    return Settings() 