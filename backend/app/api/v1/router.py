from fastapi import APIRouter
from app.api.v1 import similar_errors
from app.api.v1 import document_labels
from app.api.v1 import qa_sources
from app.api.v1 import vector_index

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
from app.api.v1 import knowledge_points
from app.api.v1 import management, data_governance, learning_settings, reports
from app.api.v1 import knowledge_review
from app.api.v1 import feedback

api_router = APIRouter()
api_router.include_router(vector_index.router)
api_router.include_router(document_labels.router)
api_router.include_router(similar_errors.router)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(documents.router)
api_router.include_router(practice.router)
api_router.include_router(error_analysis.router)
api_router.include_router(review.router)
api_router.include_router(stats.router)
api_router.include_router(ai_analysis.router)
api_router.include_router(qa_sources.router)
api_router.include_router(qa.router)
api_router.include_router(vocabulary.router)
api_router.include_router(vocabulary_review.router)
api_router.include_router(knowledge_points.router)
api_router.include_router(management.router)
api_router.include_router(data_governance.router)
api_router.include_router(learning_settings.router)
api_router.include_router(reports.router)
api_router.include_router(knowledge_review.router)
api_router.include_router(feedback.router)
