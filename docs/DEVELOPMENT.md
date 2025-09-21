## Development

### Setup

```bash
python -m venv .venv
. .venv/Scripts/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements/api.txt
uvicorn app.main:app --reload --port 8000
```

Optional workers:

```bash
pip install -r requirements/worker.txt
celery -A celery_worker.celery_app.celery_app worker -l info
python -m celery_worker.beat
```

### Linting

- Keep code formatted and typed; follow FastAPI and Pydantic practices.

### Notes

- Routers live in `app/api/v1/`; add new routers and include them in `app/main.py`.
- Prefer dependency-injected Supabase client.


