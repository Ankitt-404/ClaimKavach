import argon2
import os
from dotenv import load_dotenv
import time 
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
import jwt
import secrets
from functools import lru_cache
load_dotenv()

TOKEN_ALGORITHM = "HS256"
MINIMUM_SECRET_LENGTH = 32

password_hasher = PasswordHash.recommended()


class InvalidTokenError(Exception):
    """The token is expired, tampered with, unsigned or malformed."""


def get_jwt_secret() -> str:
    secret = os.environ["JWT_SECRET"]
    if len(secret) < MINIMUM_SECRET_LENGTH:
        raise RuntimeError("JWT_SECRET must be set in .env and be atleast 32 characters")
    return secret

def get_token_lifetime_seconds():
    return int(os.environ.get("JWT_EXPIRE_MINUTES", "60")) * 60

def hash_password(plain_password: str) -> str:
    return password_hasher.hash(plain_password)

def verify_password(stored_hash: str, plain_password: str) -> bool:
    try:
        return password_hasher.verify(plain_password, stored_hash)
    except UnknownHashError:
        return False

def create_access_token(user_id: str, lifetime_seconds: int | None = None) -> str:
    issued_at = int(time.time())
    lifetime = get_token_lifetime_seconds() if lifetime_seconds is None else lifetime_seconds
    payload = {"sub": user_id, "iat" : issued_at, "exp" : issued_at + lifetime}
    return jwt.encode(payload, get_jwt_secret(), algorithm=TOKEN_ALGORITHM)


def decode_access_token(token:str) -> str:
    """Returns the user id. The role is read from the database never from the token"""
    try:
        claims = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[TOKEN_ALGORITHM],
            options={"require":["sub", "exp"]},
        )
    except jwt.PyJWTError as error:
        raise InvalidTokenError("invalid token") from error
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise InvalidTokenError("invalid subject")
    return user_id

@lru_cache(maxsize=1)
def get_placeholder_hash() -> str:
    return hash_password(secrets.token_urlsafe(24))