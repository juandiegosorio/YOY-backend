#!/usr/bin/env python3
"""
Celery Worker Script for Background Task Processing

This script starts a Celery worker that processes transcription and AI analysis tasks.
Optimized for I/O-bound tasks (API calls, file downloads) on Windows.
"""

from celery_worker.celery_app import celery_app
import celery_worker.tasks  # Import tasks module so worker knows about them

if __name__ == "__main__":
    # Start the worker with threads pool for I/O-bound tasks
    celery_app.worker_main([
        'worker',
        '--loglevel=info',
        '--pool=threads',  # Optimal for I/O-bound tasks (API calls, downloads)
        '--concurrency=4',  # 4 threads for moderate concurrency
        '--queues=transcription,analysis,celery',
        '--without-heartbeat',
        '--without-gossip',
        '--without-mingle',
    ]) 