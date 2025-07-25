from celery import Celery
from shared.config.settings import get_settings
import os

settings = get_settings()

celery_app = Celery(
    "therapy_app",
    broker=settings.celery_broker_url
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,
    task_soft_time_limit=25 * 60,
    worker_max_tasks_per_child=50,
    worker_prefetch_multiplier=1,
    broker_transport_options={
        "region": os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
        # "queue_name_prefix": "your-prefix-",  # Optional: prefix for all queues
        "visibility_timeout": 3600,  # seconds, how long a message is invisible after a worker picks it up
        "polling_interval": 1,       # seconds, how often to poll SQS
        # "wait_time_seconds": 20,   # long polling (max 20s), reduces empty responses
        # "predefined_queues": {...} # If you want to define custom queue URLs
    },
)

celery_app.conf.broker_heartbeat = 30