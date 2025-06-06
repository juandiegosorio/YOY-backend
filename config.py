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

    class Config:
        env_file = ".env"

@lru_cache()
def get_settings():
    return Settings() 