#!/usr/bin/env python3
"""
Celery Worker Entry Point
"""

import sys
import os
from pathlib import Path

# Add shared modules to path
current_dir = Path(__file__).resolve().parent.parent
sys.path.append(str(current_dir))

from celery_worker.celery_app import celery_app
import celery_worker.tasks  # Import tasks

if __name__ == "__main__":
    celery_app.worker_main([
        'worker',
        '--loglevel=info',
        '--pool=threads',
        '--concurrency=4',
        '--queues=transcription,analysis,celery',
        '--without-heartbeat',
        '--without-gossip',
        '--without-mingle',
    ])