from fastapi import APIRouter, Depends, HTTPException, status
from typing import List
from datetime import datetime
from supabase import Client # ADDED for type hinting

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.models.base import User, UserProfileUpdate
from app.api.v1.auth import get_current_user
from shared.config.database import get_supabase_client # MODIFIED: Changed from importing global supabase instance

router = APIRouter(
    prefix="/terapeuta",
    tags=["terapeuta"]
)

@router.get("/perfil", response_model=User)
async def get_terapeuta_profile(
    current_user: dict = Depends(get_current_user),
    supabase: Client = Depends(get_supabase_client) # ADDED supabase client dependency
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo los terapeutas pueden acceder a este recurso"
        )
    
    # Get user profile from users table
    response = supabase.table('users').select('*').eq('id', current_user.get('id')).execute()
    
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado"
        )
    
    return response.data[0]

@router.put("/perfil", response_model=User)
async def update_terapeuta_profile(
    profile_update: UserProfileUpdate,
    current_user: dict = Depends(get_current_user),
    supabase: Client = Depends(get_supabase_client) # ADDED supabase client dependency
):
    if current_user.get('role') != "terapeuta":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo los terapeutas pueden acceder a este recurso"
        )
    update_data = profile_update.dict(exclude_unset=True)
    # Update user profile
    response = supabase.table('users').update(update_data).eq('id', current_user.get('id')).execute()
    
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado"
        )
    
    return response.data[0]