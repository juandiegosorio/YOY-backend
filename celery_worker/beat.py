#!/usr/bin/env python3
"""
Celery Beat Scheduler Script

This script starts the Celery beat scheduler that triggers periodic tasks
like monthly WhatsApp summaries.
"""

import sys
import os
from pathlib import Path

# Add shared modules to path
current_dir = Path(__file__).resolve().parent.parent
sys.path.append(str(current_dir))

from celery_worker.celery_app import celery_app
import celery_worker.tasks  # Import tasks module

if __name__ == "__main__":
    # Start the beat scheduler using Celery's Service class
    from celery.beat import Service
    import logging
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    logger = logging.getLogger('celery.beat')
    
    print("🚀 Starting Celery Beat scheduler...")
    print("📅 Schedule loaded:")
    
    # Display the loaded schedule
    for task_name, task_config in celery_app.conf.beat_schedule.items():
        print(f"  • {task_name}: {task_config['task']}")
        print(f"    Schedule: {task_config['schedule']}")
    
    print("\n✅ Beat scheduler is running... (Press Ctrl+C to stop)")
    
    beat_service = Service(
        app=celery_app,
        schedule_filename='celerybeat-schedule'
    )
    
    try:
        beat_service.start()
    except KeyboardInterrupt:
        print("\n🛑 Beat scheduler stopped by user")
    except Exception as e:
        print(f"\n❌ Beat scheduler error: {e}")
        raise

