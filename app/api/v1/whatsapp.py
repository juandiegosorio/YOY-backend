from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timedelta, timezone
from shared.config.database import get_supabase_client
from shared.config.settings import get_settings
from shared.services.whatsapp_service import whatsapp_service
from app.api.v1.auth import get_current_user

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])


class SendTestMessageBody(BaseModel):
    to_phone_e164: str
    first_name: Optional[str] = "Prueba"
    sessions_count: Optional[int] = 1
    total_text: Optional[str] = "$0"


@router.post("/send-test")
async def send_test_message(
    body: SendTestMessageBody,
    current_user: dict = Depends(get_current_user)
):
    if current_user.get("role") != "terapeuta":
        raise HTTPException(status_code=403, detail="Only therapists can send test messages")
    settings = get_settings()
    components = [
        {"type": "header", "parameters": [{"type": "text", "text": body.first_name}]},
        {"type": "body", "parameters": [
            {"type": "text", "text": str(body.sessions_count)},
            {"type": "text", "text": body.total_text},
        ]},
    ]
    try:
        result = whatsapp_service.send_template_message(
            body.to_phone_e164,
            settings.whatsapp_template_name,
            settings.whatsapp_language_code,
            components,
        )
        return {"status": "sent", "result": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class SendFirstMessageBody(BaseModel):
    to_phone_e164: str


@router.post("/send-first-message")
async def send_first_message(
    body: SendFirstMessageBody,
    current_user: dict = Depends(get_current_user)
):
    if current_user.get("role") != "terapeuta":
        raise HTTPException(status_code=403, detail="Only therapists can send first messages")
    try:
        result = whatsapp_service.send_first_message_template(body.to_phone_e164)
        return {"status": "sent", "result": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


