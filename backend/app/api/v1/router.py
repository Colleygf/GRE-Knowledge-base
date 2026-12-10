from fastapi import APIRouter

from app.api.v1 import auth, health, profile
from app.api.v1 import documents
from app.api.v1 import practice

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(documents.router)
api_router.include_router(practice.router)
