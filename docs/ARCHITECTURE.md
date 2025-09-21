## Architecture

### Overview

- Framework: FastAPI (`app/main.py`)
- Data: Supabase client (`shared/config/database.py`)
- Config: Pydantic Settings (`shared/config/settings.py`)
- Models/Schemas: Pydantic (`shared/models/base.py`)
- Background jobs: Celery (`celery_worker/`)
- AI: LangChain/LangGraph OpenAI agent (`shared/services/ai_service.py`)
- Messaging: WhatsApp Graph API (`shared/services/whatsapp_service.py`)
- Media: AWS S3 (via `app/api/v1/aws_bucket.py` + env config)

### Application composition

`app/main.py` registers routers under `/api/v1` and configures CORS. Core routers include:

- `auth` – authentication/JWT, Google login, password reset/change
- `pacientes` – patients CRUD and unified views
- `sesiones` – sessions CRUD, patient views, S3 download links, AI analysis
- `tipo_sesion` – session type CRUD per therapist with pricing
- `invitations` – invitation workflow via email/WhatsApp
- `sesion_asincrona`, `aws_bucket`, `whatsapp`, `ai_agent` – supporting features

### Data access

- Supabase REST client instantiated once and shared via DI.
- Pydantic schemas define request/response models.

### Background processing

- Celery app configured in `celery_worker/celery_app.py` (SQS-ready broker).
- Tasks in `celery_worker/tasks.py` handle:
  - Video transcription via ElevenLabs
  - AI session analysis (LangChain/OpenAI)
  - Monthly WhatsApp summaries
- Optional scheduler in `celery_worker/beat.py`.

### Security

- JWT auth with role checks in endpoints.
- CORS allowlist configured in `app/main.py`.
