from __future__ import annotations

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth_service import authenticate_and_issue_token
from app.core.errors import InvalidCredentialsError
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=512)


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> JSONResponse:  # noqa: B008
    """Authenticate by username and password and issue a bearer access token."""
    try:
        response_body = authenticate_and_issue_token(
            db,
            username=payload.username,
            password=payload.password,
        )
    except InvalidCredentialsError:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"error_code": "INVALID_CREDENTIALS", "detail": "Invalid username or password"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    return JSONResponse(status_code=status.HTTP_200_OK, content=response_body)
