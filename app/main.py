import sys
import os
from pathlib import Path

from mangum import Mangum

# Add shared modules to path
current_dir = Path(__file__).resolve().parent.parent
sys.path.append(str(current_dir))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1 import (
    auth,
    pacientes,
    sesiones,
    ejercicio,
    modulo,
    paciente_ejercicio,
    paciente_modulo,
    modulo_ejercicio,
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


# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8080", 
        "http://localhost:8081", 
        "http://127.0.0.1:8080",
        "http://localhost:5173",
        "https://de1f-191-156-4-71.ngrok-free.app",
        "https://*.ngrok-free.app",
        "https://*.ngrok.app",
        "https://*.ngrok.io",
        "https://*.amazonaws.com",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["*"],
    max_age=3600,
)

# Include routers
app.include_router(auth.router, prefix="/api/v1")
app.include_router(terapeuta.router, prefix="/api/v1")
app.include_router(pacientes.router, prefix="/api/v1")
app.include_router(sesiones.router, prefix="/api/v1")
app.include_router(tipo_sesion.router, prefix="/api/v1")
app.include_router(ejercicio.router, prefix="/api/v1")
app.include_router(modulo.router, prefix="/api/v1")
app.include_router(paciente_ejercicio.router, prefix="/api/v1")
app.include_router(paciente_modulo.router, prefix="/api/v1")
app.include_router(modulo_ejercicio.router, prefix="/api/v1")
app.include_router(ai_agent.router, prefix="/api/v1")
app.include_router(invitations.router, prefix="/api/v1")
app.include_router(sesion_asincrona.router, prefix="/api/v1")
app.include_router(aws_bucket.router, prefix="/api/v1")

handler = Mangum(app)

@app.get("/")
async def root():
    return {"message": "Welcome to the JOY API"} 