## Services

### AI Agent (`shared/services/ai_service.py`)

- LangGraph + LangChain OpenAI `ChatOpenAI`
- Context loaders for patient and therapist views via Supabase
- Generates therapist insights and patient-support responses
- Also provides `analyze_session(session_data)` used by Celery tasks

Environment:

- `OPENAI_API_KEY`

### WhatsApp (`shared/services/whatsapp_service.py`)

- Uses Meta Graph API v20.0 to send template messages
- `send_template_message`, `send_first_message_template`, `send_invitation_template`

