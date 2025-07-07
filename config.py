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
    
    # Email settings for invitations
    smtp_server: str = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_username: str = os.getenv("SMTP_USERNAME", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from_name: str = os.getenv("SMTP_FROM_NAME", "JOY Platform")
    frontend_url: str = os.getenv("FRONTEND_URL", "http://localhost:5173")

    class Config:
        env_file = ".env"

@lru_cache()
def get_settings():
    return Settings() 