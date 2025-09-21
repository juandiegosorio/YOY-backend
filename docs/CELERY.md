## Celery workers

### App and broker

- Celery app in `celery_worker/celery_app.py`
- Broker URL from `CELERY_BROKER_URL` (supports AWS SQS)
- Transport options include region, visibility timeout, polling interval

### Tasks (`celery_worker/tasks.py`)

- `transcribe_video(draft_id, s3_file_key, s3_url, num_voces)`
  - Download from S3, extract audio, transcribe via ElevenLabs, format diarized script
  - Update draft progress in Supabase
- `analyze_session(draft_id)`
  - Use LangChain/OpenAI agent to generate `analisis_ia` for a draft
- `analyze_existing_session(session_id)`
  - Generate and store analysis for an existing session
- `send_monthly_whatsapp_summaries(year?, month?)`
  - Aggregate last month sessions per patient, compute totals, send WhatsApp template

### Beat scheduler

- `celery_worker/beat.py` runs a simple scheduler
- Default schedule sends monthly WhatsApp summaries on day 1 at `WHATSAPP_SEND_HOUR_UTC`

### Run

```bash
celery -A celery_worker.celery_app.celery_app worker -l info
python -m celery_worker.beat
```


