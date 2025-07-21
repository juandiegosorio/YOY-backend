from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from app.api.v1.auth import get_current_user
from shared.services.ai_service import create_therapy_agent, UserType
from shared.config.settings import get_settings
from supabase import create_client

router = APIRouter(prefix="/ai-agent", tags=["AI Agent"])

settings = get_settings()
supabase = create_client(settings.supabase_url, settings.supabase_key)

class ChatRequest(BaseModel):
    message: str
    patient_id: Optional[str] = None  # For patient-specific context in therapist chat

class ChatResponse(BaseModel):
    response: str
    user_type: str
    timestamp: str

class SessionAnalysisRequest(BaseModel):
    tipo_sesion: str
    numero_sesion: Optional[int] = None
    fecha: str
    transcripcion: str
    notas: Optional[str] = None
    temas_importantes: Optional[str] = None
    intencion: Optional[str] = None
    observaciones: Optional[str] = None

class SessionAnalysisResponse(BaseModel):
    analysis: str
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

@router.post("/patient-chat", response_model=ChatResponse)
async def patient_chat_restricted(
    request: ChatRequest,
    current_user = Depends(get_current_user)
):
    """
    Restricted chat endpoint specifically for patients
    - Only allows patients to access their own data
    - Excludes therapist notes and confidential information
    - Acts as therapeutic assistant role
    """
    # Enforce patient-only access
    if current_user.get('role') != "paciente":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint is only available for patients."
        )
    
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI agent is not available. Please check OpenAI API configuration."
        )
    
    try:
        user_id = current_user.get('id')
        
        # Get patient ID from user ID
        try:
            patient_response = supabase.table("paciente").select("id").eq("user_id", user_id).execute()
            if not patient_response.data:
                raise HTTPException(status_code=404, detail="Patient record not found")
            patient_id = patient_response.data[0]['id']
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Error finding patient record: {str(e)}")
        
        # Get patient's sessions (excluding therapist notes)
        sessions_response = supabase.table("sesion").select(
            "id, fecha, numero_sesion, transcripcion, analisis_ia, duracion_minutos"
        ).eq("paciente_id", patient_id).execute()
        
        sessions = sessions_response.data if sessions_response.data else []
        
        # Get patient's assigned exercises
        exercises_response = supabase.table("paciente_ejercicio").select(
            "ejercicio_id, asignado_en"
        ).eq("paciente_id", patient_id).execute()
        
        exercise_details = []
        if exercises_response.data:
            for assignment in exercises_response.data:
                exercise_response = supabase.table("ejercicio").select(
                    "id, titulo, descripcion, categoria"
                ).eq("id", assignment['ejercicio_id']).execute()
                if exercise_response.data:
                    exercise_details.append(exercise_response.data[0])
        
        # Create restricted patient context
        patient_context = {
            "user_type": "patient",
            "patient_id": patient_id,
            "user_name": current_user.get("name", "Paciente"),
            "sessions": [
                {
                    "numero_sesion": s.get("numero_sesion"),
                    "fecha": s.get("fecha"),
                    "transcripcion_disponible": bool(s.get("transcripcion")),
                    "analisis_ia": s.get("analisis_ia"),
                    "duracion_minutos": s.get("duracion_minutos")
                }
                for s in sessions
            ],
            "exercises": exercise_details,
            "total_sessions": len(sessions),
            "restrictions": [
                "Only provide information about this specific patient",
                "Never reveal therapist notes or confidential information", 
                "Do not mention information about other patients or therapists",
                "Maintain a supportive therapeutic assistant role",
                "Do not provide medical diagnoses",
                "Focus on emotional wellbeing and support",
                "Do not answer questions about app development or technical details"
            ]
        }
        
        # Generate response using the agent with patient context
        # The agent will automatically load patient context and use the patient system prompt
        response = await agent.chat(
            user_id=patient_id,  # Use patient_id instead of user_id for proper context loading
            user_type=UserType.PATIENT,
            query=request.message
        )
        
        return ChatResponse(
            response=response,
            user_type="patient",
            timestamp=str(datetime.utcnow())
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing patient chat request: {str(e)}"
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
        user_type = UserType.THERAPIST if current_user.get('role') == "terapeuta" else UserType.PATIENT
        
        # Load context using the agent's internal method
        if user_type == UserType.PATIENT:
            context = await agent._load_patient_context(current_user.get('id'))
        else:
            context = await agent._load_therapist_context(current_user.get('id'))
        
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

@router.post("/analyze-session", response_model=SessionAnalysisResponse)
async def analyze_session(
    request: SessionAnalysisRequest,
    current_user = Depends(get_current_user)
):
    """
    Generate AI analysis for therapy session data
    """
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI agent is not available. Please check OpenAI API configuration."
        )
    
    try:
        # Convert request to dict for analysis
        session_data = request.model_dump()
        
        # Generate analysis using the agent
        analysis = await agent.analyze_session(session_data)
        
        return SessionAnalysisResponse(
            analysis=analysis,
            timestamp=str(datetime.utcnow())
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error generating session analysis: {str(e)}"
        )

@router.get("/debug-therapist")
async def debug_therapist_data(current_user = Depends(get_current_user)):
    """
    Debug endpoint to check therapist data and sessions
    """
    try:
        therapist_id = current_user.get('id')
        print(f"Debug: Therapist ID: {therapist_id}")
        print(f"Debug: Current user: {current_user}")
        
        # Check therapist in users table
        therapist_response = supabase.table("users").select("*").eq("id", therapist_id).execute()
        print(f"Debug: Therapist found in users: {len(therapist_response.data) if therapist_response.data else 0}")
        
        # Check patients relationship
        user_paciente_response = supabase.table("users_paciente").select("*").eq("user_id", therapist_id).execute()
        print(f"Debug: Patient relationships: {len(user_paciente_response.data) if user_paciente_response.data else 0}")
        
        # Check sessions directly
        sessions_response = supabase.table("sesion").select("*").eq("terapeuta_id", therapist_id).execute()
        sessions = sessions_response.data if sessions_response.data else []
        print(f"Debug: Sessions found: {len(sessions)}")
        
        # Check all sessions to see what therapist IDs exist
        all_sessions_response = supabase.table("sesion").select("terapeuta_id, id, fecha, paciente_id").execute()
        all_sessions = all_sessions_response.data if all_sessions_response.data else []
        unique_therapist_ids = set([s.get('terapeuta_id') for s in all_sessions if s.get('terapeuta_id')])
        
        return {
            "therapist_id": therapist_id,
            "therapist_id_type": str(type(therapist_id)),
            "therapist_found": len(therapist_response.data) if therapist_response.data else 0,
            "patient_relationships": len(user_paciente_response.data) if user_paciente_response.data else 0,
            "sessions_found": len(sessions),
            "all_sessions_count": len(all_sessions),
            "unique_therapist_ids_in_sessions": list(unique_therapist_ids),
            "sample_sessions": sessions[:3] if sessions else [],
            "patient_relationships_data": user_paciente_response.data if user_paciente_response.data else []
        }
        
    except Exception as e:
        return {"error": str(e)} 