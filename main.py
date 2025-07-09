import sys
import os
from pathlib import Path

# Add the current directory to Python path
current_dir = Path(__file__).resolve().parent
sys.path.append(str(current_dir))
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers import (
    pacientes,
    sesiones,
    ejercicio,
    modulo,
    paciente_ejercicio,
    paciente_modulo,
    modulo_ejercicio,
    auth,
    terapeuta,
    ai_agent,
    tipo_sesion,
    invitations,
    sesion_asincrona,
    aws_bucket
)

app = FastAPI(
    title="JOY API",
    description="API para gestionar pacientes y sesiones de psicoterapia",
    version="1.0.0"
)

# Configure CORS - Updated for ngrok and S3
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8080", 
        "http://localhost:8081", 
        "http://127.0.0.1:8080",
        "http://localhost:5173",  # Vite default
        "https://de1f-191-156-4-71.ngrok-free.app",  # ✅ Add your specific frontend URL
        "https://*.ngrok-free.app",  # ngrok domains
        "https://*.ngrok.app",       # ngrok domains
        "https://*.ngrok.io",        # ngrok legacy domains
        "https://*.amazonaws.com",   # S3 endpoints
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["*"],
    max_age=3600,
)

# Include routers
app.include_router(auth.router)
app.include_router(terapeuta.router)
app.include_router(pacientes.router)
app.include_router(sesiones.router)
app.include_router(tipo_sesion.router)
app.include_router(ejercicio.router)
app.include_router(modulo.router)
app.include_router(paciente_ejercicio.router)
app.include_router(paciente_modulo.router)
app.include_router(modulo_ejercicio.router)
app.include_router(ai_agent.router)
app.include_router(invitations.router)
app.include_router(sesion_asincrona.router)
app.include_router(aws_bucket.router)

@app.get("/")
async def root():
    return {"message": "Welcome to the JOY API"}