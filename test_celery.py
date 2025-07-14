#!/usr/bin/env python3
"""
Simple test script to verify Celery worker is functioning
"""

from celery_app import celery_app
import time

# Simple test task
@celery_app.task
def test_task(message):
    print(f"🧪 Test task received: {message}")
    time.sleep(2)  # Simulate some work
    return f"✅ Test completed: {message}"

if __name__ == "__main__":
    print("🚀 Starting Celery test...")
    
    # Send test task
    result = test_task.delay("Hello from test!")
    print(f"📝 Task ID: {result.id}")
    
    # Wait for result
    try:
        final_result = result.get(timeout=10)
        print(f"🎉 Success: {final_result}")
    except Exception as e:
        print(f"❌ Error: {e}") 