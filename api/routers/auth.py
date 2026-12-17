import logging
from typing import Annotated
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from settings import database_settings,auth_settings
from api.auth.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from database.session import get_db
from database.schemas.user import User
from api.models.user import RefreshRequest, Token, UserCreate, UserOut
from logging_config import log_context

auth_router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token, auth_settings.SECRET_KEY, algorithms=[auth_settings.ALGORITHM]
        )
        user_id: str | None = payload.get("sub")
        token_type: str | None = payload.get("type")
        if user_id is None or token_type != "access":
            logger.warning("Auth rejected: token missing subject or wrong type (type=%r)", token_type)
            raise credentials_exception
        user_pk = int(user_id)
    except (jwt.InvalidTokenError, ValueError) as exc:
        logger.warning("Auth rejected: invalid access token (%s)", type(exc).__name__)
        raise credentials_exception

    result = await db.execute(select(User).where(User.id == user_pk))
    user = result.scalar_one_or_none()
    if user is None:
        logger.warning("Auth rejected: token user not found (user_id=%s)", user_pk)
        raise credentials_exception
    with log_context(user_id=user.id):
        logger.debug("Authenticated request for user=%s", user.id)
    return user


@auth_router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def signup(
    payload: UserCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    logger.info("Signup attempt: email=%s", payload.email)
    existing = await db.execute(select(User).where(User.email == payload.email))
    if existing.scalar_one_or_none():
        logger.warning("Signup rejected: email already registered (%s)", payload.email)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
    )
    try:
        db.add(user)
        await db.commit()
        await db.refresh(user)
    except Exception:
        logger.exception("Signup failed while saving user: email=%s", payload.email)
        raise
    with log_context(user_id=user.id):
        logger.info("User signed up: user_id=%s email=%s", user.id, user.email)
    return user


@auth_router.post("/login", response_model=Token)
async def login(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Token:
    result = await db.execute(select(User).where(User.email == form_data.username))
    user = result.scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.hashed_password):
        logger.warning("Login failed: invalid credentials for email=%s", form_data.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    with log_context(user_id=user.id):
        logger.info("Login succeeded: user_id=%s email=%s", user.id, user.email)
    return Token(
        access_token=create_access_token(subject=str(user.id)),
        refresh_token=create_refresh_token(subject=str(user.id)),
    )


@auth_router.post("/refresh", response_model=Token)
async def refresh_tokens(
    body: RefreshRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Token:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired refresh token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            body.refresh_token, auth_settings.SECRET_KEY, algorithms=[auth_settings.ALGORITHM]
        )
        user_id: str | None = payload.get("sub")
        token_type: str | None = payload.get("type")
        if user_id is None or token_type != "refresh":
            logger.warning("Token refresh rejected: missing subject or wrong type (type=%r)", token_type)
            raise credentials_exception
        user_pk = int(user_id)
    except (jwt.InvalidTokenError, ValueError) as exc:
        logger.warning("Token refresh rejected: invalid token (%s)", type(exc).__name__)
        raise credentials_exception

    result = await db.execute(select(User).where(User.id == user_pk))
    user = result.scalar_one_or_none()
    if not user:
        logger.warning("Token refresh rejected: user not found (user_id=%s)", user_pk)
        raise credentials_exception
    with log_context(user_id=user.id):
        logger.info("Token refreshed: user_id=%s", user.id)
    return Token(
        access_token=create_access_token(subject=str(user.id)),
        refresh_token=create_refresh_token(subject=str(user.id)),
    )


@auth_router.get("/me", response_model=UserOut)
async def read_users_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    return current_user
