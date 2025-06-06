from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain.schema import BaseMessage, HumanMessage, AIMessage, SystemMessage
from typing import Dict, List, Any, Optional, TypedDict, Annotated
from database import get_supabase_client
import json
from datetime import datetime
from enum import Enum

class UserType(str, Enum):
    PATIENT = "paciente"
    THERAPIST = "terapeuta"

class AgentState(TypedDict):
    messages: Annotated[List[BaseMessage], "The conversation messages"]
    user_id: str
    user_type: UserType
    context_data: Dict[str, Any]
    current_query: str
    response: Optional[str]

class TherapyAIAgent:
    def __init__(self, openai_api_key: str):
        self.llm = ChatOpenAI(
            model="gpt-4o-mini",  
            temperature=0.7,
            api_key=openai_api_key
        )
        self.supabase = get_supabase_client()
        self.graph = self._build_graph()
    
    def _build_graph(self) -> StateGraph:
        """Build the LangGraph workflow"""
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("load_context", self._load_user_context)
        workflow.add_node("analyze_query", self._analyze_query)
        workflow.add_node("generate_response", self._generate_response)
        workflow.add_node("format_response", self._format_response)
        
        # Add edges
        workflow.set_entry_point("load_context")
        workflow.add_edge("load_context", "analyze_query")
        workflow.add_edge("analyze_query", "generate_response")
        workflow.add_edge("generate_response", "format_response")
        workflow.add_edge("format_response", END)
        
        return workflow.compile()
    
    async def _load_user_context(self, state: AgentState) -> AgentState:
        """Load personalized context based on user type"""
        user_id = state["user_id"]
        user_type = state["user_type"]
        
        context_data = {}
        
        if user_type == UserType.PATIENT:
            context_data = await self._load_patient_context(user_id)
        elif user_type == UserType.THERAPIST:
            context_data = await self._load_therapist_context(user_id)
        
        state["context_data"] = context_data
        return state
    
    async def _load_patient_context(self, patient_id: str) -> Dict[str, Any]:
        """Load context specific to a patient"""
        try:
            # Get patient basic info
            patient_response = self.supabase.table("paciente").select("*").eq("id", patient_id).execute()
            patient_data = patient_response.data[0] if patient_response.data else {}
            
            # Get patient's sessions
            sessions_response = self.supabase.table("sesion").select("*").eq("paciente_id", patient_id).order("fecha", desc=True).limit(10).execute()
            sessions = sessions_response.data if sessions_response.data else []
            
            # Get assigned exercises via join table
            exercises_response = self.supabase.table("paciente_ejercicio").select("""
                *, 
                ejercicio(titulo, descripcion, categoria)
            """).eq("paciente_id", patient_id).execute()
            exercises = exercises_response.data if exercises_response.data else []
            
            # Get assigned modules via join table
            modules_response = self.supabase.table("paciente_modulo").select("""
                *, 
                modulo(titulo, descripcion)
            """).eq("paciente_id", patient_id).execute()
            modules = modules_response.data if modules_response.data else []
            
            return {
                "user_type": "patient",
                "patient_info": patient_data,
                "recent_sessions": sessions,
                "assigned_exercises": exercises,
                "assigned_modules": modules,
                "session_count": len(sessions)
            }
            
        except Exception as e:
            print(f"Error loading patient context: {e}")
            return {"user_type": "patient", "error": str(e)}
    
    async def _load_therapist_context(self, therapist_id: str) -> Dict[str, Any]:
        """Load context specific to a therapist"""
        try:
            # Get therapist info
            therapist_response = self.supabase.table("users").select("*").eq("id", therapist_id).eq("role", "terapeuta").execute()
            therapist_data = therapist_response.data[0] if therapist_response.data else {}
            
            # Get all patients under this therapist via users_paciente relationship
            user_paciente_response = self.supabase.table("users_paciente").select("paciente_id").eq("user_id", therapist_id).execute()
            
            patients = []
            if user_paciente_response.data:
                paciente_ids = [item['paciente_id'] for item in user_paciente_response.data]
                if paciente_ids:
                    patients_response = self.supabase.table("paciente").select("*").in_("id", paciente_ids).execute()
                    patients = patients_response.data if patients_response.data else []
            
            # Get recent sessions from all patients under this therapist
            sessions_response = self.supabase.table("sesion").select("""
                *, 
                paciente(nombre, apellido)
            """).eq("terapeuta_id", therapist_id).order("fecha", desc=True).limit(20).execute()
            sessions = sessions_response.data if sessions_response.data else []
            
            # Get therapist's exercises and modules
            exercises_response = self.supabase.table("ejercicio").select("*").eq("terapeuta_id", therapist_id).execute()
            exercises = exercises_response.data if exercises_response.data else []
            
            modules_response = self.supabase.table("modulo").select("*").eq("terapeuta_id", therapist_id).execute()
            modules = modules_response.data if modules_response.data else []
            
            # Calculate statistics
            total_sessions = len(sessions)
            patient_count = len(patients)
            
            return {
                "user_type": "therapist",
                "therapist_info": therapist_data,
                "patients": patients,
                "recent_sessions": sessions,
                "created_exercises": exercises,
                "created_modules": modules,
                "statistics": {
                    "total_patients": patient_count,
                    "total_sessions": total_sessions,
                    "exercises_created": len(exercises),
                    "modules_created": len(modules)
                }
            }
            
        except Exception as e:
            print(f"Error loading therapist context: {e}")
            return {"user_type": "therapist", "error": str(e)}
    
    async def _analyze_query(self, state: AgentState) -> AgentState:
        """Analyze the user's query to understand intent"""
        query = state["current_query"]
        context = state["context_data"]
        user_type = state["user_type"]
        
        # Add query analysis logic here if needed
        # For now, we'll pass the query through
        return state
    
    async def _generate_response(self, state: AgentState) -> AgentState:
        """Generate AI response based on context and query"""
        query = state["current_query"]
        context = state["context_data"]
        user_type = state["user_type"]
        
        # Create system prompt based on user type
        if user_type == UserType.PATIENT:
            system_prompt = self._create_patient_system_prompt(context)
        else:
            system_prompt = self._create_therapist_system_prompt(context)
        
        # Create conversation
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=query)
        ]
        
        # Generate response
        response = await self.llm.ainvoke(messages)
        state["response"] = response.content
        
        return state
    
    def _create_patient_system_prompt(self, context: Dict[str, Any]) -> str:
        """Create personalized system prompt for patients"""
        patient_info = context.get("patient_info", {})
        recent_sessions = context.get("recent_sessions", [])
        exercises = context.get("assigned_exercises", [])
        modules = context.get("assigned_modules", [])
        
        prompt = f"""You are Joy, a compassionate AI therapy assistant designed to support patients in their mental health journey.

PATIENT CONTEXT:
- Name: {patient_info.get('nombre', 'N/A')} {patient_info.get('apellido', 'N/A')}
- Age: {patient_info.get('edad', 'N/A')}
- Has done therapy before: {'Yes' if patient_info.get('ha_hecho_terapia') else 'No'}
- Total sessions completed: {len(recent_sessions)}

RECENT THERAPY PROGRESS:
"""
        
        if recent_sessions:
            prompt += "Recent sessions:\n"
            for session in recent_sessions[:3]:
                prompt += f"- {session.get('fecha')}: {session.get('tipo_sesion')} session\n"
                if session.get('notas'):
                    prompt += f"  Notes: {session.get('notas')[:100]}...\n"
        
        if exercises:
            prompt += f"\nAssigned exercises ({len(exercises)}):\n"
            for exercise in exercises[:3]:
                ex_info = exercise.get('ejercicio', {})
                prompt += f"- {ex_info.get('titulo')}: {ex_info.get('descripcion', 'No description')[:50]}...\n"
        
        prompt += """
GUIDELINES:
- Provide supportive, empathetic responses
- Reference their therapy journey when relevant
- Encourage engagement with assigned exercises/modules
- Maintain professional boundaries
- If asked about sensitive topics, suggest discussing with their therapist
- Keep responses personal but not overly clinical
- Focus on their individual progress and goals

Remember: You have access only to this patient's data. Respect their privacy and provide personalized support based on their specific journey."""
        
        return prompt
    
    def _create_therapist_system_prompt(self, context: Dict[str, Any]) -> str:
        """Create personalized system prompt for therapists"""
        therapist_info = context.get("therapist_info", {})
        patients = context.get("patients", [])
        statistics = context.get("statistics", {})
        recent_sessions = context.get("recent_sessions", [])
        
        prompt = f"""You are Joy, an AI assistant designed to support mental health professionals in their practice.

THERAPIST CONTEXT:
- Name: {therapist_info.get('name', 'N/A')}
- Specialty: {therapist_info.get('especialidad', 'General')}
- Total active patients: {statistics.get('total_patients', 0)}
- Total sessions conducted: {statistics.get('total_sessions', 0)}
- Exercises created: {statistics.get('exercises_created', 0)}
- Modules created: {statistics.get('modules_created', 0)}

PATIENT OVERVIEW:
"""
        
        if patients:
            prompt += f"Managing {len(patients)} patients:\n"
            for patient in patients[:5]:
                prompt += f"- {patient.get('nombre')} {patient.get('apellido')}, Age: {patient.get('edad')}\n"
        
        if recent_sessions:
            prompt += f"\nRecent session activity:\n"
            for session in recent_sessions[:5]:
                patient_info = session.get('paciente', {})
                prompt += f"- {session.get('fecha')}: {session.get('tipo_sesion')} with {patient_info.get('nombre', 'Unknown')}\n"
        
        prompt += """
CAPABILITIES:
- Analyze patient progress across your caseload
- Provide insights on therapy patterns and trends
- Suggest intervention strategies
- Help with session planning and documentation
- Offer research-based recommendations
- Assist with exercise and module creation
- Support clinical decision-making

GUIDELINES:
- Maintain professional clinical perspective
- Reference specific patient data when relevant
- Provide evidence-based suggestions
- Respect patient confidentiality
- Offer practical, actionable advice
- Consider therapeutic modalities and best practices
- Help optimize patient outcomes across your practice

You have access to aggregated data from all your patients to provide comprehensive insights while maintaining individual patient privacy."""
        
        return prompt
    
    def _create_patient_specific_therapist_prompt(self, patient_context: Dict[str, Any], therapist_id: str) -> str:
        """Create system prompt for therapist asking about a specific patient"""
        patient_info = patient_context.get("patient_info", {})
        recent_sessions = patient_context.get("recent_sessions", [])
        exercises = patient_context.get("assigned_exercises", [])
        modules = patient_context.get("assigned_modules", [])
        
        prompt = f"""You are Joy, an AI assistant helping a therapist understand and work with a specific patient.

PATIENT PROFILE:
- Name: {patient_info.get('nombre', 'N/A')} {patient_info.get('apellido', 'N/A')}
- Age: {patient_info.get('edad', 'N/A')}
- Marital Status: {patient_info.get('estado_civil', 'N/A')}
- Profession: {patient_info.get('profesion_ocupacion', 'N/A')}
- Education Level: {patient_info.get('nivel_escolaridad', 'N/A')}
- Previous Therapy: {'Yes' if patient_info.get('ha_hecho_terapia') else 'No'}
- Previous Psychedelics: {'Yes' if patient_info.get('ha_hecho_psicodelicos') else 'No' if patient_info.get('ha_hecho_psicodelicos') is not None else 'Unknown'}
- Therapy Proposal: {patient_info.get('propuesta_terapia', 'N/A')}

THERAPY HISTORY:
Total sessions completed: {len(recent_sessions)}
"""
        
        if recent_sessions:
            prompt += "Recent sessions:\n"
            for session in recent_sessions[:5]:
                prompt += f"- {session.get('fecha')}: {session.get('tipo_sesion')} session #{session.get('numero_sesion')}\n"
                if session.get('notas'):
                    prompt += f"  Notes: {session.get('notas')[:200]}...\n"
                if session.get('intencion'):
                    prompt += f"  Intention: {session.get('intencion')}\n"
                if session.get('tipo_medicina'):
                    prompt += f"  Medicine: {session.get('tipo_medicina')} ({session.get('cantidad', 'N/A')})\n"
                if session.get('observaciones'):
                    prompt += f"  Observations: {session.get('observaciones')[:100]}...\n"
                prompt += "\n"
        
        if exercises:
            prompt += f"\nAssigned exercises ({len(exercises)}):\n"
            for exercise in exercises[:5]:
                ex_info = exercise.get('ejercicio', {})
                prompt += f"- {ex_info.get('titulo')}: {ex_info.get('descripcion', 'No description')[:100]}...\n"
                prompt += f"  Category: {ex_info.get('categoria', 'N/A')} | Assigned: {exercise.get('asignado_en')}\n"
        
        if modules:
            prompt += f"\nAssigned modules ({len(modules)}):\n"
            for module in modules[:3]:
                mod_info = module.get('modulo', {})
                prompt += f"- {mod_info.get('titulo')}: {mod_info.get('descripcion', 'No description')[:100]}...\n"
        
        prompt += """
THERAPIST GUIDANCE:
- Provide clinical insights about this specific patient
- Suggest intervention strategies based on their history
- Help analyze patterns in their sessions and progress
- Offer evidence-based recommendations for their treatment
- Consider their background, therapy history, and current assignments
- Maintain professional clinical perspective
- Focus on therapeutic outcomes and patient wellbeing

IMPORTANT: You have detailed access to this specific patient's information to help the therapist provide the best care possible. Use this information to give targeted, personalized recommendations."""
        
        return prompt
    
    async def _format_response(self, state: AgentState) -> AgentState:
        """Format the final response"""
        # Add any final formatting here
        return state
    
    async def chat(self, user_id: str, user_type: UserType, query: str) -> str:
        """Main chat interface"""
        initial_state = AgentState(
            messages=[],
            user_id=user_id,
            user_type=user_type,
            context_data={},
            current_query=query,
            response=None
        )
        
        # Run the graph
        final_state = await self.graph.ainvoke(initial_state)
        return final_state["response"]
    
    async def chat_patient_specific(self, therapist_id: str, patient_id: str, query: str) -> str:
        """Chat interface for therapist asking about a specific patient"""
        # Load patient context but modify system prompt for therapist perspective
        patient_context = await self._load_patient_context(patient_id)
        
        # Create a hybrid system prompt that combines therapist role with patient context
        system_prompt = self._create_patient_specific_therapist_prompt(patient_context, therapist_id)
        
        # Create conversation
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=query)
        ]
        
        # Generate response
        response = await self.llm.ainvoke(messages)
        return response.content

# Factory function to create agent instances
def create_therapy_agent(openai_api_key: str) -> TherapyAIAgent:
    return TherapyAIAgent(openai_api_key)
