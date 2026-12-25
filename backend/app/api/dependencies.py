import os
from dataclasses import dataclass
from functools import lru_cache

import redis
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text, func, select
from sqlalchemy.orm import Session
from app.llm.client import build_default_client
from app.auth import InvalidTokenError, decode_access_token
from app.db import database_engine
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def get_llm_client():
    return build_default_client()

@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str
    role: str


def get_database_session():
    with Session(database_engine) as database_session:
        yield database_session


@lru_cache(maxsize=1)
def get_redis_client():
    return redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    database_session: Session = Depends(get_database_session),
) -> AuthenticatedUser:
    unauthenticated = HTTPException(
        status_code=401,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthenticated
    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise unauthenticated
    user = database_session.get(User,user_id)
    if user is None:
        raise unauthenticated
    return AuthenticatedUser(user_id=user.id, email=user.email, role=user.role)


def require_role(required_role: str):
    def check_role(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if current_user.role != required_role:
            raise HTTPException(status_code=403, detail="You do not have access to this resource")
        return current_user

    return check_role


require_claimant = require_role("claimant")
require_adjuster = require_role("adjuster")