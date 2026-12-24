"""FastAPI application factory and HTTP configuration."""

from contextlib import asynccontextmanager
import logging
import json
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from app.config import PROJECT_ROOT, Settings
from app.database import create_database_engine, initialize_database
from app.routers.health import router as health_router
from app.routers.auth import router as auth_router
from app.routers.admin import router as admin_router
from app.routers.incidents import router as incidents_router
from app.routers.assessment import router as assessment_router
from app.routers.contacts import router as contacts_router
from app.routers.communications import router as communications_router
from app.routers.evidence import router as evidence_router


STATIC_DIR = PROJECT_ROOT / "app" / "static"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; base-uri 'self'; object-src 'none'; "
    "script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root_logger = logging.getLogger()
    if not any(isinstance(item.formatter, JsonLogFormatter) for item in root_logger.handlers):
        root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_environment()
    configure_logging()
    logger = logging.getLogger("shield")

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        engine = create_database_engine(app_settings.database_url)
        application.state.engine = engine
        application.state.session_factory = sessionmaker(
            bind=engine,
            autoflush=False,
            expire_on_commit=False,
        )
        try:
            initialize_database(engine)
            logger.info("Database schema initialized.")
            yield
        finally:
            engine.dispose()
            logger.info("Database engine disposed.")

    application = FastAPI(
        title="SHIELD | Personal Safety & Evidence Protection",
        description="Privacy-conscious personal safety and digital evidence foundation.",
        version="0.2.0",
        lifespan=lifespan,
    )
    application.state.settings = app_settings

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path == "/api" or request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(admin_router)
    application.include_router(incidents_router)
    application.include_router(assessment_router)
    application.include_router(contacts_router)
    application.include_router(communications_router)
    application.include_router(evidence_router)

    @application.get("/", include_in_schema=False)
    def root() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields = [
            ".".join(str(part) for part in error.get("loc", ())[1:])
            for error in exc.errors()
        ]
        logger.info("Request validation failed for %s: %s", request.url.path, fields)
        return JSONResponse(
            status_code=422,
            content={"detail": "Request validation failed.", "fields": fields},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled request error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    return application


app = create_app()
