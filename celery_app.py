from celery import Celery
from config import get_settings

settings = get_settings()

# Create Celery app
celery_app = Celery(
    "therapy_app",
    broker=settings.celery_broker_url
)

# Celery configuration
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,  # 30 minutes timeout
    task_soft_time_limit=25 * 60,  # 25 minutes soft timeout
    worker_max_tasks_per_child=50,
    worker_prefetch_multiplier=1
)

# Optional: Enable heartbeats for better monitoring
celery_app.conf.broker_heartbeat = 30 