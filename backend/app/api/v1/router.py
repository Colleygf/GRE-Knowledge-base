from fastapi import APIRouter

from app.api.v1 import auth, health, profile
from app.api.v1 import documents
from app.api.v1 import error_analysis
from app.api.v1 import practice
from app.api.v1 import review
from app.api.v1 import stats
from app.api.v1 import ai_analysis
from app.api.v1 import qa
from app.api.v1 import vocabulary
from app.api.v1 import vocabulary_review

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(documents.router)
api_router.include_router(practice.router)
api_router.include_router(error_analysis.router)
api_router.include_router(review.router)
api_router.include_router(stats.router)
api_router.include_router(ai_analysis.router)
api_router.include_router(qa.router)
api_router.include_router(vocabulary.router)
api_router.include_router(vocabulary_review.router)
