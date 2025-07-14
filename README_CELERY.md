# Celery Background Tasks Setup

This document explains how to set up and run background tasks for video transcription and AI analysis using Celery with RabbitMQ.

## Prerequisites

1. **RabbitMQ**: Make sure RabbitMQ is installed and running
2. **Environment Variable**: Ensure `CELERY_BROKER_URL` is set in your `.env` file

```bash
# Example .env setting
CELERY_BROKER_URL=amqp://localhost
```

## Installation

Dependencies are already added to `requirements.txt`:
- `celery==5.3.4`
- `kombu==5.3.3`

## Running the System

### 1. Start RabbitMQ (if not already running)
```bash
# On Windows (if using Chocolatey)
choco install rabbitmq
rabbitmq-server

# On macOS (if using Homebrew)
brew install rabbitmq
brew services start rabbitmq

# On Ubuntu/Debian
sudo systemctl start rabbitmq-server
```

### 2. Start the Celery Worker
```bash
cd backend
python worker.py
```

Or alternatively:
```bash
cd backend
celery -A celery_app worker --loglevel=info --queues=transcription,analysis,celery --concurrency=2
```

### 3. Start your FastAPI Application
```bash
cd backend
uvicorn main:app --reload
```

## API Endpoints

### Background Transcription
```http
POST /sesiones-asincronas/start-transcription/{draft_id}
```
Starts background video transcription for a session draft.

### Background AI Analysis  
```http
POST /sesiones-asincronas/start-analysis/{draft_id}
```
Starts background AI analysis for a session draft (requires existing transcript).

### Complete Processing
```http
POST /sesiones-asincronas/start-processing/{draft_id}
```
Starts both transcription and analysis in sequence.

### Check Progress
```http
GET /sesiones-asincronas/progress/{draft_id}
```
Check the current status and progress of background tasks.

## Task Flow

1. **User uploads video** and creates a session draft
2. **User clicks "Generate Transcript"** → calls `/start-transcription/{draft_id}`
3. **Background task starts** → draft status changes to `transcribiendo`
4. **User can check progress** → calls `/progress/{draft_id}` periodically
5. **When complete** → draft status returns to `borrador` with transcript available
6. **User clicks "Generate Analysis"** → calls `/start-analysis/{draft_id}`
7. **AI analysis runs** → draft status changes to `procesando`
8. **When complete** → draft status returns to `borrador` with analysis available

## Draft States

- `borrador`: Ready for user interaction
- `transcribiendo`: Transcription in progress
- `procesando`: AI analysis in progress  
- `fallido`: Task failed (check `mensaje_error`)
- `completado`: Draft finalized as session

## Monitoring

- Worker logs show real-time task progress
- Database `sesion_borrador_temporal` table tracks state
- Frontend polls `/progress/{draft_id}` to update UI

## Error Handling

- Tasks automatically retry up to 2 times with exponential backoff
- Failed tasks update draft status to `fallido` with error message
- Temporary files are always cleaned up

## Configuration

Key settings in `celery_app.py`:
- **Task timeout**: 30 minutes hard limit, 25 minutes soft limit
- **Max retries**: 2 attempts per task
- **Concurrency**: 2 workers (suitable for single client)
- **Queues**: `transcription`, `analysis`, `celery` 