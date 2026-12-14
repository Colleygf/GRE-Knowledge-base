from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.envelope import envelope
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(request: Request) -> dict:
    settings = get_settings()
    return envelope(
        request,
        {"status": "ok", "app": settings.app_name, "env": settings.app_env},
    )


@router.get("/ready")
async def ready(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        raise AppError(
            "DEPENDENCY_UNAVAILABLE",
            "数据库暂不可用",
            503,
            details={"component": "database"},
        ) from exc
    return envelope(
        request,
        {"status": "ready", "database": "up", "llm": "configured" if get_settings().deepseek_api_key.get_secret_value() else "not_configured"},
    )
