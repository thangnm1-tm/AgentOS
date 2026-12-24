from __future__ import annotations

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db

SCHEMA_HEAD = "0004_active_membership"

router = APIRouter(tags=["health"])


@router.get("/live")
def live() -> dict[str, str]:
    """Process liveness check; does not touch the database."""
    return {"status": "live"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> JSONResponse:  # noqa: B008
    """Readiness check verifying live database connectivity and migration version."""
    try:
        conn_info = db.execute(text("SELECT version(), current_database(), current_user")).first()
        revisions = db.scalars(text("SELECT version_num FROM alembic_version")).all()
        db.rollback()
    except (SQLAlchemyError, OSError):
        try:
            db.rollback()
        except Exception:
            pass
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "error_code": "DB_UNAVAILABLE"},
        )

    if conn_info is None or revisions != [SCHEMA_HEAD]:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "error_code": "SCHEMA_INCOMPATIBLE"},
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "ready",
            "db_connected": True,
            "schema_version": SCHEMA_HEAD,
        },
    )
