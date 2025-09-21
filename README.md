## YOY Backend

FastAPI backend with Supabase, Celery workers, AI services, WhatsApp messaging, and S3 media handling.

### Quick start

```bash
python -m venv .venv
. .venv/Scripts/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements/api.txt
uvicorn app.main:app --reload --port 8000
```

Workers (optional, for background processing):

```bash
pip install -r requirements/worker.txt
celery -A celery_worker.celery_app.celery_app worker -l info
python -m celery_worker.beat  # optional scheduler
```

### Documentation

- `docs/ARCHITECTURE.md` – structure, modules, flow
- `docs/ENVIRONMENT.md` – environment variables
- `docs/ROUTES.md` – main endpoints overview
- `docs/AUTHENTICATION.md` – JWT, Google, password reset/change
- `docs/CELERY.md` – tasks and scheduled jobs
- `docs/SERVICES.md` – AI agent, WhatsApp
- `docs/STORAGE.md` – Supabase, S3, temp files
- `docs/DEVELOPMENT.md` and `docs/DEPLOYMENT.md`


