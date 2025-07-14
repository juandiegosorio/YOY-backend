#!/usr/bin/env python3
"""
Check if all required environment variables are set
"""

import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

required_vars = [
    'CELERY_BROKER_URL',
    'ELEVENLABS_API_KEY',
    'AWS_ACCESS_KEY_ID',
    'AWS_SECRET_ACCESS_KEY',
    'AWS_REGION',
    'S3_BUCKET_NAME',
    'SUPABASE_URL',
    'SUPABASE_KEY'
]

print("🔍 Checking Environment Variables...")
missing_vars = []

for var in required_vars:
    value = os.getenv(var)
    if value:
        print(f"✅ {var}: {'*' * min(len(value), 8)}...")
    else:
        print(f"❌ {var}: NOT SET")
        missing_vars.append(var)

if missing_vars:
    print(f"\n⚠️  Missing variables: {', '.join(missing_vars)}")
else:
    print("\n🎉 All environment variables are set!") 