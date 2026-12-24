from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.artifact_service import (
    get_artifact_metadata,
    read_artifact_bytes,
    sanitize_filename,
    serialize_artifact,
    store_artifact_stream,
)
from app.core.errors import (
    ArtifactIntegrityError,
    ForbiddenRoleError,
    PayloadTooLargeError,
    ResourceNotFoundError,
    UnsupportedMediaTypeError,
)
from app.core.security import get_current_identity
from app.db.models import Identity
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/artifacts", tags=["artifacts"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_artifact(
    workspace_id: UUID,
    request: Request,
    content_type: str | None = Header(default=None, alias="Content-Type"),
    filename: str | None = Header(default=None, alias="X-Artifact-Filename"),
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Stream and persist an immutable workspace-scoped artifact."""
    try:
        response_body = await store_artifact_stream(
            db,
            identity_id=identity.id,
            workspace_id=workspace_id,
            filename=filename,
            content_type=content_type,
            chunks=request.stream(),
        )
    except UnsupportedMediaTypeError as exc:
        return JSONResponse(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            content={"error_code": "UNSUPPORTED_MEDIA_TYPE", "detail": str(exc)},
        )
    except PayloadTooLargeError as exc:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={"error_code": "ARTIFACT_TOO_LARGE", "detail": str(exc)},
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )
    except ForbiddenRoleError as exc:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error_code": "FORBIDDEN", "detail": str(exc)},
        )
    except ArtifactIntegrityError as exc:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error_code": "ARTIFACT_INTEGRITY_ERROR", "detail": str(exc)},
        )

    return JSONResponse(status_code=status.HTTP_201_CREATED, content=response_body)


@router.get("/{artifact_id}")
def get_artifact(
    workspace_id: UUID,
    artifact_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> JSONResponse:
    """Fetch workspace-scoped artifact metadata."""
    try:
        artifact = get_artifact_metadata(
            db,
            workspace_id=workspace_id,
            identity_id=identity.id,
            artifact_id=artifact_id,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )

    return JSONResponse(status_code=status.HTTP_200_OK, content=serialize_artifact(artifact))


@router.get("/{artifact_id}/download", response_model=None)
def download_artifact(
    workspace_id: UUID,
    artifact_id: UUID,
    identity: Identity = Depends(get_current_identity),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> Response:
    """Download verified artifact bytes with SHA-256 and no-store cache headers."""
    try:
        artifact, data = read_artifact_bytes(
            db,
            workspace_id=workspace_id,
            identity_id=identity.id,
            artifact_id=artifact_id,
        )
    except ResourceNotFoundError:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error_code": "NOT_FOUND", "detail": "Resource not found"},
        )
    except ArtifactIntegrityError as exc:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error_code": "ARTIFACT_INTEGRITY_ERROR", "detail": str(exc)},
        )

    safe_name = sanitize_filename(artifact.filename)
    return Response(
        content=data,
        status_code=status.HTTP_200_OK,
        media_type=artifact.media_type,
        headers={
            "X-Artifact-SHA256": artifact.sha256.strip().lower(),
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
