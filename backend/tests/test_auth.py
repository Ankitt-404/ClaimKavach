import time

import jwt
import pytest

from app.auth import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    get_jwt_secret,
    hash_password,
    verify_password,
)


def test_correct_password_verifies():
    stored_hash = hash_password("correct-horse-battery")
    assert verify_password(stored_hash, "correct-horse-battery")


def test_wrong_password_fails():
    stored_hash = hash_password("correct-horse-battery")
    assert not verify_password(stored_hash, "wrong-horse-battery")


def test_garbage_hash_fails_instead_of_crashing():
    assert not verify_password("not-a-real-hash", "anything-at-all")


def test_hash_is_salted_and_not_the_password():
    first_hash = hash_password("same-password-123")
    second_hash = hash_password("same-password-123")
    assert first_hash != "same-password-123"
    assert first_hash != second_hash


def test_valid_token_returns_the_user_id():
    token = create_access_token("user-123")
    assert decode_access_token(token) == "user-123"


def test_expired_token_is_rejected():
    token = create_access_token("user-123", lifetime_seconds=-10)
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_tampered_signature_is_rejected():
    token = create_access_token("user-123")
    header, payload, signature = token.split(".")
    flipped_first_character = "A" if signature[0] != "A" else "B"
    tampered_token = ".".join([header, payload, flipped_first_character + signature[1:]])
    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered_token)


def test_token_signed_with_another_secret_is_rejected():
    now = int(time.time())
    forged_token = jwt.encode(
        {"sub": "user-123", "iat": now, "exp": now + 600}, "x" * 40, algorithm="HS256"
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged_token)


def test_unsigned_token_is_rejected():
    now = int(time.time())
    unsigned_token = jwt.encode(
        {"sub": "user-123", "iat": now, "exp": now + 600}, None, algorithm="none"
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(unsigned_token)


def test_token_without_expiry_is_rejected():
    token_without_expiry = jwt.encode(
        {"sub": "user-123", "iat": int(time.time())}, get_jwt_secret(), algorithm="HS256"
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token_without_expiry)