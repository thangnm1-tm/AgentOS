from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api import artifacts, auth, health, sessions, tools, turns
from app.core.errors import (
    ArtifactIntegrityError,
    PayloadTooLargeError,
    ToolPolicyDeniedError,
    ToolSchemaValidationError,
    UnsupportedMediaTypeError,
)
from app.core.releases import ReleaseSnapshotError


def create_app() -> FastAPI:
    """Create and configure the AgentOS 2.1 W1 FastAPI application."""
    application = FastAPI(title="AgentOS 2.1 API", version="0.1.0")

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "error_code" in exc.detail:
            return JSONResponse(
                status_code=exc.status_code,
                content=exc.detail,
                headers=exc.headers,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": "HTTP_ERROR", "detail": str(exc.detail)},
            headers=exc.headers,
        )

    @application.exception_handler(ReleaseSnapshotError)
    async def snapshot_error_handler(_request: Request, _exc: ReleaseSnapshotError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error_code": "SOURCE_SNAPSHOT_INVALID",
                "detail": "Source snapshot unavailable or integrity check failed",
            },
        )

    @application.exception_handler(SQLAlchemyError)
    async def sqlalchemy_error_handler(_request: Request, _exc: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "error_code": "DATABASE_ERROR",
                "detail": "Database operation failed",
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error_code": "INTERNAL_ERROR",
                "detail": "Internal server error",
            },
        )

    @application.exception_handler(PayloadTooLargeError)
    async def payload_too_large_handler(_request: Request, exc: PayloadTooLargeError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "detail": str(exc)},
        )

    @application.exception_handler(UnsupportedMediaTypeError)
    async def unsupported_media_type_handler(
        _request: Request,
        exc: UnsupportedMediaTypeError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "detail": str(exc)},
        )

    @application.exception_handler(ToolPolicyDeniedError)
    async def tool_policy_denied_handler(_request: Request, exc: ToolPolicyDeniedError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "detail": str(exc)},
        )

    @application.exception_handler(ToolSchemaValidationError)
    async def tool_schema_validation_handler(
        _request: Request,
        exc: ToolSchemaValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "detail": str(exc)},
        )

    @application.exception_handler(ArtifactIntegrityError)
    async def artifact_integrity_error_handler(
        _request: Request,
        exc: ArtifactIntegrityError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error_code": exc.error_code, "detail": str(exc)},
        )

    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(sessions.router)
    application.include_router(turns.router)
    application.include_router(artifacts.router)
    application.include_router(tools.router)
    return application


app = create_app()
