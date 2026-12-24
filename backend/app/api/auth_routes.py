from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import text, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from  app.models import User
from app import login_throttle
from app.api.dependencies import (
    AuthenticatedUser,
    get_current_user,
    get_database_session,
    get_redis_client,
)
from app.auth import create_access_token, get_placeholder_hash, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(max_length=128)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MeResponse(BaseModel):
    user_id: str
    email: str
    role: str


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(
    register_request: RegisterRequest,
    database_session: Session = Depends(get_database_session),
):
    email = register_request.email.lower()

    new_user = User(
        email=email,
        password_hash=hash_password(register_request.password),
        role="claimant"
    )
    database_session.add(new_user)
    try:
        database_session.commit()
    except IntegrityError:
        database_session.rollback()
        raise HTTPException(status_code=409, detail="Could not register with these details")
    return TokenResponse(access_token=create_access_token(new_user.id))


@router.post("/login", response_model=TokenResponse)
def login(
    login_request: LoginRequest,
    request: Request,
    database_session: Session = Depends(get_database_session),
    redis_client=Depends(get_redis_client),
):
    email = login_request.email.lower()
    client_ip = request.client.host if request.client else "unknown"

    if login_throttle.is_blocked(redis_client, email, client_ip):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again later.")

    user = database_session.scalar(select(User).where(func.lower(User.email) == email))
    stored_hash= user.password_hash if user else get_placeholder_hash()
    password_is_correct= verify_password(stored_hash, login_request.password)


    if user is None or not password_is_correct:
        login_throttle.record_failure(redis_client, email, client_ip)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    login_throttle.clear_email_failures(redis_client, email)
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=MeResponse)
def me(current_user: AuthenticatedUser = Depends(get_current_user)):
    return MeResponse(
        user_id=current_user.user_id, email=current_user.email, role=current_user.role
    )