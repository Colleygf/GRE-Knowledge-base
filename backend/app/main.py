import logging
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app import models  # noqa: F401  注册 ORM 表
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger("gre_kb")


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        supplied = request.headers.get("X-Request-ID", "")
        request_id = supplied if re.fullmatch(r'[A-Za-z0-9._-]{1,64}', supplied) else uuid.uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "details": exc.details or {},
                "request_id": request_id,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        details = [
            {"loc": list(item.get("loc", [])), "msg": item.get("msg", ""), "type": item.get("type", "")}
            for item in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_ERROR",
                "message": "请求参数不合法",
                "details": details,
                "request_id": request_id,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "")
        # Exception messages/SQL parameters can contain private text or credential hashes.
        logger.error("unhandled error request_id=%s type=%s", request_id, type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_ERROR",
                "message": "服务器内部错误",
                "details": {},
                "request_id": request_id,
            },
        )

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    static_path = Path(__file__).parent / 'static'
    app.mount('/assets', StaticFiles(directory=static_path), name='assets')

    @app.get('/demo', include_in_schema=False)
    async def demo():
        return RedirectResponse('/home', status_code=303)

    @app.get('/login', include_in_schema=False)
    async def login_page():
        return FileResponse(static_path / 'login.html', headers={'Cache-Control': 'no-store'})

    @app.get('/home', include_in_schema=False)
    async def home_page():
        return FileResponse(static_path / 'home.html', headers={'Cache-Control': 'no-store'})

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse('/home', status_code=303)

    return app


app = create_app()
