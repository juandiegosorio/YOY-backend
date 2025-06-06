from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from routers.auth import get_current_user
from langgraph_agent import create_therapy_agent, UserType
from config import get_settings

router = APIRouter(prefix="/ai-agent", tags=["AI Agent"])

settings = get_settings()

class ChatRequest(BaseModel):
    message: str
    patient_id: Optional[str] = None  # For patient-specific context in therapist chat

class ChatResponse(BaseModel):
    response: str
    user_type: str
    timestamp: str

# Initialize the agent using settings
try:
    agent = create_therapy_agent(settings.openai_api_key)  # Use settings instead of os.getenv
except Exception as e:
    print(f"Warning: Could not initialize AI agent: {e}")
    agent = None

@router.post("/chat", response_model=ChatResponse)
async def chat_with_agent(
    request: ChatRequest,
    current_user = Depends(get_current_user)
):
    """
    Chat with the personalized AI agent
    - For patients: personalized with their own therapy data
    - For therapists: personalized with all their patients' data
    """
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI agent is not available. Please check OpenAI API configuration."
        )
    
    try:
        # Determine user type and ID based on current user
        user_type = UserType.THERAPIST if current_user.get('role') == "terapeuta" else UserType.PATIENT
        user_id = current_user.get('id')
        
        # If therapist is asking about specific patient, modify the agent behavior
        if user_type == UserType.THERAPIST and request.patient_id:
            # Create patient-specific context for therapist
            response = await agent.chat_patient_specific(
                therapist_id=user_id,
                patient_id=request.patient_id,
                query=request.message
            )
        else:
            # Regular chat with user's own context
            response = await agent.chat(
                user_id=user_id,
                user_type=user_type,
                query=request.message
            )
        
        return ChatResponse(
            response=response,
            user_type=user_type.value,
            timestamp=str(datetime.utcnow())
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing chat request: {str(e)}"
        )

@router.get("/context")
async def get_agent_context(current_user = Depends(get_current_user)):
    """
    Get the current user's context that the AI agent has access to
    Useful for debugging and transparency
    """
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI agent is not available."
        )
    
    try:
        user_type = UserType.THERAPIST if current_user.role == "terapeuta" else UserType.PATIENT
        
        # Load context using the agent's internal method
        if user_type == UserType.PATIENT:
            context = await agent._load_patient_context(current_user.id)
        else:
            context = await agent._load_therapist_context(current_user.id)
        
        # Remove sensitive information before returning
        safe_context = {
            "user_type": context.get("user_type"),
            "statistics": context.get("statistics", {}),
            "data_summary": {
                "sessions_count": len(context.get("recent_sessions", [])),
                "exercises_count": len(context.get("assigned_exercises", [])) if user_type == UserType.PATIENT else len(context.get("created_exercises", [])),
                "modules_count": len(context.get("assigned_modules", [])) if user_type == UserType.PATIENT else len(context.get("created_modules", [])),
            }
        }
        
        if user_type == UserType.THERAPIST:
            safe_context["data_summary"]["patients_count"] = len(context.get("patients", []))
        
        return safe_context
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error getting context: {str(e)}"
        ) 