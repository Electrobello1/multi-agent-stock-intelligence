
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID
import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from Backend.database.connection import (
    get_db,
    SessionLocal
)

from Backend.memory.postgres_memory import PostgresMemory
from Backend.services.auth_service import AuthService


logger = logging.getLogger("uvicorn.error")


# =========================================================
# OAUTH2 CONFIGURATION
# =========================================================

# oauth2_scheme = OAuth2PasswordBearer(
#     tokenUrl="/auth/token"
# )

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/auth/login"
)

def get_auth_db_factory():
    return SessionLocal
# =========================================================
# AUTHENTICATED USER CONTEXT
# =========================================================

@dataclass(frozen=True)
class CurrentUserContext:
    """
    Lightweight authenticated user object.

    Contains plain values, not a live SQLAlchemy
    ORM object or database session.
    """

    id: UUID | str | int
    email: str
    username: str | None = None
    is_verified: bool | None = None


# =========================================================
# AUTH SERVICE DEPENDENCY
# =========================================================

def get_auth_service(
    db: Session = Depends(get_db)
) -> AuthService:
    """
    Retained for regular authentication endpoints
    such as login, registration, and password reset.
    """

    postgres_memory = PostgresMemory(db)

    return AuthService(
        postgres_memory=postgres_memory
    )


# =========================================================
# AUTHENTICATION ERROR
# =========================================================

def credentials_exception() -> HTTPException:

    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials.",
        headers={
            "WWW-Authenticate": "Bearer"
        }
    )


# =========================================================
# CURRENT USER - SHORT-LIVED DATABASE SESSION
# =========================================================
def get_current_user(
    token: Annotated[
        str,
        Depends(oauth2_scheme)
    ],
    db_factory=Depends(get_auth_db_factory)
) -> CurrentUserContext:

    try:
        with db_factory() as db:

            postgres_memory = PostgresMemory(db)

            auth_service = AuthService(
                postgres_memory=postgres_memory
            )

            user = auth_service.get_current_user(token)

            if not user:
                raise credentials_exception()

            current_user = CurrentUserContext(
                id=user.id,
                email=user.email,
                username=getattr(
                    user,
                    "username",
                    None
                ),
                is_verified=getattr(
                    user,
                    "is_verified",
                    None
                )
            )

        # Session is closed here.
        return current_user

    except HTTPException:
        raise

    except SQLAlchemyError:
        logger.exception(
            "Database error during authentication"
        )
        raise

    except Exception as exc:
        raise credentials_exception() from exc