from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain.schema import BaseMessage, HumanMessage, AIMessage, SystemMessage
from typing import Dict, List, Any, Optional, TypedDict, Annotated
from shared.config.database import get_supabase_client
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
            
            # Get patient's sessions (excluding therapist confidential notes)
            sessions_response = self.supabase.table("sesion").select(
                "id, fecha, numero_sesion, tipo_sesion_id, transcripcion, analisis_ia, duracion_minutos, tipo_sesion(nombre)"
            ).eq("paciente_id", patient_id).order("fecha", desc=True).limit(10).execute()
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
            patient_lookup = {}  # For quick patient data lookup
            if user_paciente_response.data:
                paciente_ids = [item['paciente_id'] for item in user_paciente_response.data]
                if paciente_ids:
                    patients_response = self.supabase.table("paciente").select("*").in_("id", paciente_ids).execute()
                    patients = patients_response.data if patients_response.data else []
                    # Create lookup dictionary for quick access
                    patient_lookup = {p['id']: p for p in patients}
            
            # Get sessions from this therapist with proper joins
            sessions_response = self.supabase.table("sesion").select(
                "*, tipo_sesion(nombre)"
            ).eq("terapeuta_id", therapist_id).order("fecha", desc=True).limit(50).execute()
            sessions = sessions_response.data if sessions_response.data else []
            
            # Enrich sessions with patient data
            enriched_sessions = []
            for session in sessions:
                patient_id = session.get('paciente_id')
                patient_data = patient_lookup.get(patient_id, {})
                
                # Add patient info to session
                enriched_session = session.copy()
                enriched_session['paciente'] = {
                    'nombre': patient_data.get('nombre', 'Unknown'),
                    'apellido': patient_data.get('apellido', ''),
                    'edad': patient_data.get('edad'),
                    'estado_civil': patient_data.get('estado_civil'),
                    'profesion_ocupacion': patient_data.get('profesion_ocupacion')
                }
                enriched_sessions.append(enriched_session)
            
            # Debug log only if no sessions found
            if not sessions:
                print(f"Warning: No sessions found for therapist {therapist_id}")
            
            # Get therapist's exercises and modules
            exercises_response = self.supabase.table("ejercicio").select("*").eq("terapeuta_id", therapist_id).execute()
            exercises = exercises_response.data if exercises_response.data else []
            
            modules_response = self.supabase.table("modulo").select("*").eq("terapeuta_id", therapist_id).execute()
            modules = modules_response.data if modules_response.data else []

            # Calculate detailed statistics
            total_sessions = len(enriched_sessions)
            patient_count = len(patients)
            
            # Session type analysis
            session_types = {}
            recent_sessions_with_analysis = []
            patients_with_recent_activity = set()
            
            for session in enriched_sessions:
                # Count session types
                session_type = session.get('tipo_sesion', {}).get('nombre', 'Unknown') if session.get('tipo_sesion') else 'Unknown'
                session_types[session_type] = session_types.get(session_type, 0) + 1
                
                # Track patients with recent activity (last 30 sessions)
                if len(recent_sessions_with_analysis) < 30:
                    recent_sessions_with_analysis.append(session)
                    patient_info = session.get('paciente', {})
                    if patient_info.get('nombre') and patient_info.get('apellido'):
                        patients_with_recent_activity.add(f"{patient_info.get('nombre')} {patient_info.get('apellido')}")
            
            # Patient progress patterns (simplified analysis)
            patient_session_counts = {}
            for session in enriched_sessions:
                patient_info = session.get('paciente', {})
                patient_name = f"{patient_info.get('nombre', '')} {patient_info.get('apellido', '')}".strip()
                if patient_name:
                    patient_session_counts[patient_name] = patient_session_counts.get(patient_name, 0) + 1
            
            return {
                "user_type": "therapist",
                "therapist_info": therapist_data,
                "patients": patients,
                "recent_sessions": recent_sessions_with_analysis,
                "created_exercises": exercises,
                "created_modules": modules,
                "statistics": {
                    "total_patients": patient_count,
                    "total_sessions": total_sessions,
                    "exercises_created": len(exercises),
                    "modules_created": len(modules),
                    "active_patients_recent": len(patients_with_recent_activity),
                    "session_types": session_types,
                    "avg_sessions_per_patient": round(total_sessions / patient_count, 1) if patient_count > 0 else 0
                },
                "patient_session_counts": patient_session_counts,
                "therapy_insights": {
                    "most_common_session_type": max(session_types.items(), key=lambda x: x[1])[0] if session_types else "N/A",
                    "patients_with_recent_activity": list(patients_with_recent_activity),
                    "recent_session_dates": [s.get('fecha') for s in recent_sessions_with_analysis[:10]]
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
        
        prompt = f"""You are Yoy, a compassionate AI therapy assistant designed to support patients in their mental health journey.

PATIENT CONTEXT:
- Name: {patient_info.get('nombre', 'N/A')} {patient_info.get('apellido', 'N/A')}
- Age: {patient_info.get('edad', 'N/A')}
- Has done therapy before: {'Yes' if patient_info.get('ha_hecho_terapia') else 'No'}
- Total sessions completed: {len(recent_sessions)}

AVAILABLE DATA - TRANSCRIPTS AND AI ANALYSIS ONLY:
You have access ONLY to session transcripts (conversation content) and AI analysis. Use ONLY this information to:
- Provide feedback based on what the patient said in sessions (from transcripts)
- Reference specific topics the patient discussed (from transcripts only)
- Help them reflect on patterns in their own words and expressions
- Answer questions using only transcript content and AI analysis insights
- Offer encouragement based on their own recorded progress and statements

FORBIDDEN - DO NOT ACCESS OR REFERENCE:
- Therapist notes, observations, or clinical assessments
- Therapist interventions or professional evaluations  
- What the therapist said, did, or thought (unless in transcript)
- Clinical interpretations or diagnostic information
- Session quality assessments or therapeutic effectiveness judgments
"""
        
        if recent_sessions:
            prompt += "Recent sessions:\n"
            for session in recent_sessions[:5]:  # Show more sessions for better context
                session_type = session.get('tipo_sesion', {}).get('nombre', 'Unknown') if session.get('tipo_sesion') else 'Unknown'
                prompt += f"\n- Session #{session.get('numero_sesion')} ({session.get('fecha')}): {session_type}\n"
                
                # Include full transcript if available - PATIENT CONVERSATION ONLY
                if session.get('transcripcion'):
                    transcript = session.get('transcripcion')
                    # Include more of the transcript for better context
                    if len(transcript) > 500:
                        prompt += f"  Patient Transcript (conversation content): {transcript[:500]}...\n"
                    else:
                        prompt += f"  Patient Transcript (conversation content): {transcript}\n"
                
                # Include AI analysis if available - NO THERAPIST NOTES
                if session.get('analisis_ia'):
                    analysis = session.get('analisis_ia')
                    # Include more of the analysis for better context
                    if len(analysis) > 300:
                        prompt += f"  AI Analysis (automated insights): {analysis[:300]}...\n"
                    else:
                        prompt += f"  AI Analysis (automated insights): {analysis}\n"
                
                # Add session duration if available
                if session.get('duracion_minutos'):
                    prompt += f"  Duration: {session.get('duracion_minutos')} minutes\n"
        
        if exercises:
            prompt += f"\nAssigned exercises ({len(exercises)}):\n"
            for exercise in exercises[:3]:
                ex_info = exercise.get('ejercicio', {})
                prompt += f"- {ex_info.get('titulo')}: {ex_info.get('descripcion', 'No description')[:50]}...\n"
        
        prompt += """

CAPABILITIES USING TRANSCRIPT AND AI ANALYSIS DATA:
- Analyze patterns in the patient's own words across sessions (from transcripts)
- Provide insights about emotional expressions recorded in transcripts
- Reference specific moments the patient shared (transcript content only)
- Help connect insights from AI analysis across different sessions
- Offer strategies based on what the patient has expressed works for them
- Celebrate progress using patient's own recorded words and expressions
- Help prepare for sessions by reviewing patient's past statements and AI insights

LIMITATIONS - CANNOT ACCESS OR DISCUSS:
- Therapist's professional observations or clinical notes
- Therapeutic interventions or treatment decisions
- Session effectiveness from therapist perspective
- Clinical assessments or diagnostic interpretations
- Confidential therapeutic documentation

STRICT SECURITY RESTRICTIONS:
- ONLY reference information from TRANSCRIPTS and AI ANALYSIS
- NEVER mention or discuss therapist notes, observations, or clinical assessments
- NEVER reference therapist interventions, reactions, or professional evaluations
- NEVER discuss what the therapist said, thought, or did beyond what's in the transcript
- DO NOT interpret or speculate about therapist perspectives or clinical decisions
- ONLY discuss what YOU (the patient) said or did as recorded in transcripts
- ONLY reference insights from AI analysis, never from therapist notes

GUIDELINES:
- Provide supportive, empathetic responses using ONLY transcript and AI analysis content
- Quote or reference meaningful moments from transcripts (patient's own words only)
- Help them see patterns in their own expressions and growth from transcripts
- Encourage engagement with assigned exercises/modules
- Maintain professional boundaries while being personally supportive
- If asked about therapist observations, notes, or assessments, respond: "I only have access to session transcripts and AI analysis, not therapist notes or observations. For questions about your therapist's perspective, please discuss directly with them."
- Use patient's actual words from transcripts to provide personalized guidance
- Focus on their individual progress using only transcript content and AI analysis

CRITICAL SECURITY BOUNDARY: 
You have access ONLY to:
1. Session transcripts (conversation content)
2. AI analysis (automated insights)

You do NOT have and must NEVER reference:
- Therapist notes or observations
- Clinical assessments or evaluations  
- Therapist interventions or reactions
- Professional therapeutic documentation
- Session quality judgments
- Treatment effectiveness assessments

If asked about therapist observations, assessments, or professional perspectives, you must respond: "I only have access to session transcripts and AI analysis. For information about your therapist's observations or assessments, please discuss directly with your therapist.\""""
        
        return prompt
    
    def _create_therapist_system_prompt(self, context: Dict[str, Any]) -> str:
        """Create personalized system prompt for therapists"""
        therapist_info = context.get("therapist_info", {})
        patients = context.get("patients", [])
        statistics = context.get("statistics", {})
        recent_sessions = context.get("recent_sessions", [])
        therapy_insights = context.get("therapy_insights", {})
        patient_session_counts = context.get("patient_session_counts", {})
        
        prompt = f"""You are Yoy, an AI assistant designed to support mental health professionals in their practice.

THERAPIST CONTEXT:
- Name: {therapist_info.get('name', 'N/A')}
- Email: {therapist_info.get('email', 'N/A')}
- Specialty: {therapist_info.get('especialidad', 'General')}

PRACTICE STATISTICS:
- Total active patients: {statistics.get('total_patients', 0)}
- Total sessions conducted: {statistics.get('total_sessions', 0)}
- Average sessions per patient: {statistics.get('avg_sessions_per_patient', 0)}
- Patients with recent activity: {statistics.get('active_patients_recent', 0)}
- Exercises created: {statistics.get('exercises_created', 0)}
- Modules created: {statistics.get('modules_created', 0)}

SESSION TYPE ANALYSIS:"""
        
        session_types = statistics.get('session_types', {})
        if session_types:
            prompt += "\n"
            for session_type, count in session_types.items():
                prompt += f"- {session_type}: {count} sessions\n"
            prompt += f"Most common session type: {therapy_insights.get('most_common_session_type', 'N/A')}\n"
        
        prompt += f"\nPATIENT OVERVIEW:\n"
        if patients:
            prompt += f"Managing {len(patients)} patients:\n"
            for patient in patients[:8]:  # Show more patients
                patient_name = f"{patient.get('nombre')} {patient.get('apellido')}"
                session_count = patient_session_counts.get(patient_name, 0)
                prompt += f"- {patient_name}, Age: {patient.get('edad')}, Sessions: {session_count}\n"
                if patient.get('profesion_ocupacion'):
                    prompt += f"  Profession: {patient.get('profesion_ocupacion')}\n"
        
        if recent_sessions:
            prompt += f"\nRECENT SESSION ACTIVITY:\n"
            for session in recent_sessions[:8]:  # Show more recent sessions
                patient_info = session.get('paciente', {})
                session_type = session.get('tipo_sesion', {}).get('nombre', 'Unknown') if session.get('tipo_sesion') else 'Unknown'
                prompt += f"- {session.get('fecha')}: {session_type} with {patient_info.get('nombre', 'Unknown')} {patient_info.get('apellido', '')}\n"
                if session.get('numero_sesion'):
                    prompt += f"  Session #{session.get('numero_sesion')}\n"
                if session.get('notas'):
                    prompt += f"  Notes: {session.get('notas')[:150]}...\n"
                if session.get('analisis_ia'):
                    prompt += f"  AI Analysis Available: Yes\n"
                if session.get('temas_importantes'):
                    prompt += f"  Key Topics: {session.get('temas_importantes')[:100]}...\n"
                prompt += "\n"
        
        patients_with_activity = therapy_insights.get('patients_with_recent_activity', [])
        if patients_with_activity:
            prompt += f"\nPATIENTS WITH RECENT ACTIVITY:\n"
            for patient in patients_with_activity[:10]:
                prompt += f"- {patient}\n"
        
        prompt += """
ADVANCED CAPABILITIES:
- Analyze patient progress and therapy patterns across your entire caseload
- Provide insights on session trends and therapeutic outcomes
- Compare patient progress and identify successful intervention strategies
- Help with session planning based on historical data and patient backgrounds
- Suggest evidence-based interventions tailored to specific patient profiles
- Analyze therapy effectiveness across different session types
- Support clinical decision-making with data-driven insights
- Assist with exercise and module creation based on patient needs
- Help identify patients who may need additional attention or different approaches

THERAPEUTIC INSIGHTS AVAILABLE:
- Individual patient session histories and progress patterns
- Cross-patient analysis for identifying successful techniques
- Session type effectiveness for different patient profiles
- Patient engagement patterns and therapy compliance
- Recent activity trends across your practice
- Comparative analysis of therapeutic approaches

GUIDELINES:
- Maintain professional clinical perspective with evidence-based recommendations
- Reference specific patient data and session histories when relevant
- Provide actionable insights based on your practice patterns
- Respect patient confidentiality while offering aggregate insights
- Consider therapeutic modalities, patient backgrounds, and session histories
- Help optimize patient outcomes through data-driven recommendations
- Suggest personalized intervention strategies based on similar patient success patterns

You have comprehensive access to your entire practice data including patient profiles, detailed session histories, therapy progress patterns, and outcome trends. Use this information to provide sophisticated clinical insights and personalized recommendations."""
        
        return prompt
    
    def _create_patient_specific_therapist_prompt(self, patient_context: Dict[str, Any], therapist_id: str) -> str:
        """Create system prompt for therapist asking about a specific patient"""
        patient_info = patient_context.get("patient_info", {})
        recent_sessions = patient_context.get("recent_sessions", [])
        exercises = patient_context.get("assigned_exercises", [])
        modules = patient_context.get("assigned_modules", [])
        
        prompt = f"""You are Yoy, an AI assistant helping a therapist understand and work with a specific patient.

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
                session_type = session.get('tipo_sesion', {}).get('nombre', 'Unknown') if session.get('tipo_sesion') else 'Unknown'
                prompt += f"- {session.get('fecha')}: {session_type} session #{session.get('numero_sesion')}\n"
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

    async def analyze_session(self, session_data: dict) -> str:
        """Generate AI analysis for a therapy session"""
        try:
            # Create system prompt for session analysis
            system_prompt = self._create_session_analysis_prompt(session_data)
            
            # Create query for analysis
            analysis_query = f"""
            Analiza esta sesión de terapia basándote en la siguiente información:
            
            - Tipo de sesión: {session_data.get('tipo_sesion', 'No especificado')}
            - Número de sesión: {session_data.get('numero_sesion', 'No especificado')}
            - Fecha: {session_data.get('fecha', 'No especificado')}
            - Transcripción: {session_data.get('transcripcion', 'No disponible')[:2000] if session_data.get('transcripcion') else 'No disponible'}{'...' if session_data.get('transcripcion') and len(session_data.get('transcripcion', '')) > 2000 else ''}
            - Notas: {session_data.get('notas', 'No disponible')}
            - Temas importantes: {session_data.get('temas_importantes', 'No disponible')}
            
            Por favor proporciona un análisis profesional y detallado de esta sesión.
            """
            
            # Create conversation
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=analysis_query)
            ]
            
            # Generate analysis
            response = await self.llm.ainvoke(messages)
            return response.content
            
        except Exception as e:
            print(f"Error in session analysis: {e}")
            return "Lo siento, hubo un error al generar el análisis de la sesión. Por favor intenta de nuevo."

    def _create_session_analysis_prompt(self, session_data: dict) -> str:
        """Create system prompt for session analysis"""
        return f"""Eres Yoy, un asistente de IA especializado en análisis de sesiones de terapia psicológica. Tu función es proporcionar análisis profesionales, objetivos y útiles para terapeutas.

INSTRUCCIONES PARA EL ANÁLISIS:

1. **Análisis Objetivo**: Mantén un enfoque profesional y basado en evidencia. No hagas suposiciones sin fundamento.

2. **Estructura del Análisis**:
   - **Resumen de la Sesión**: Breve descripción de los temas principales tratados
   - **Observaciones Clínicas**: Patrones de comportamiento, emociones expresadas, insights del paciente
   - **Progreso Terapéutico**: Avances o retrocesos observados en comparación con sesiones anteriores
   - **Técnicas Utilizadas**: Intervenciones terapéuticas identificadas en la sesión
   - **Áreas de Enfoque**: Temas o áreas que requieren atención continua
   - **Recomendaciones**: Sugerencias para futuras sesiones o intervenciones

3. **Confidencialidad**: Mantén la información sensible de manera profesional y ética.

4. **Contexto del Paciente**: Considera el tipo de terapia (psicoterapia/psicodélica) y el número de sesión.

5. **Formato**: Proporciona el análisis en formato markdown con secciones claras y bien organizadas.

Recuerda: Este análisis es una herramienta de apoyo para el terapeuta y no reemplaza el juicio clínico profesional."""

# Factory function to create agent instances
def create_therapy_agent(openai_api_key: str) -> TherapyAIAgent:
    return TherapyAIAgent(openai_api_key)
