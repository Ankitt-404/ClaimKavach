import uuid

import fakeredis
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.models import User
from app.api.auth_routes import router as auth_router
from app.api.dependencies import (
    AuthenticatedUser,
    get_database_session,
    get_redis_client,
    require_adjuster,
    require_claimant,
)
from app.auth import create_access_token, decode_access_token, hash_password

DEMO_PASSWORD = "demo-password-123"


def create_user(database_session, role: str) -> tuple[str, str]:
    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    
    user = User(email=email, password_hash=hash_password(DEMO_PASSWORD), role=role)
    database_session.add(user)
    database_session.flush()
    return user.id, email


def bearer_header(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


@pytest.fixture
def redis_client():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def api_client(database_session, redis_client):
    test_app = FastAPI()
    test_app.include_router(auth_router)

    @test_app.get("/adjuster-only")
    def adjuster_only(current_user: AuthenticatedUser = Depends(require_adjuster)):
        return {"email": current_user.email}

    @test_app.get("/claimant-only")
    def claimant_only(current_user: AuthenticatedUser = Depends(require_claimant)):
        return {"email": current_user.email}

    test_app.dependency_overrides[get_database_session] = lambda: database_session
    test_app.dependency_overrides[get_redis_client] = lambda: redis_client
    return TestClient(test_app)


def login(api_client, email, password):
    return api_client.post("/auth/login", json={"email": email, "password": password})


def test_login_returns_a_token_for_the_right_user(api_client, database_session):
    user_id, email = create_user(database_session, "claimant")
    response = login(api_client, email, DEMO_PASSWORD)
    assert response.status_code == 200
    assert decode_access_token(response.json()["access_token"]) == user_id


def test_login_ignores_email_case(api_client, database_session):
    _, email = create_user(database_session, "claimant")
    assert login(api_client, email.upper(), DEMO_PASSWORD).status_code == 200


def test_wrong_password_and_unknown_email_give_the_same_error(api_client, database_session):
    _, email = create_user(database_session, "claimant")
    wrong_password = login(api_client, email, "not-the-password")
    unknown_email = login(api_client, "nobody-here@example.com", DEMO_PASSWORD)
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_short_password_on_login_is_401_not_422(api_client, database_session):
    _, email = create_user(database_session, "claimant")
    assert login(api_client, email, "short").status_code == 401


def test_me_without_token_is_401(api_client):
    assert api_client.get("/auth/me").status_code == 401


def test_me_with_token_returns_email_and_role(api_client, database_session):
    user_id, email = create_user(database_session, "adjuster")
    response = api_client.get("/auth/me", headers=bearer_header(user_id))
    assert response.status_code == 200
    assert response.json() == {"user_id": user_id, "email": email, "role": "adjuster"}


def test_token_for_a_user_that_does_not_exist_is_401(api_client):
    response = api_client.get("/auth/me", headers=bearer_header(str(uuid.uuid4())))
    assert response.status_code == 401


def test_garbage_token_is_401(api_client):
    response = api_client.get("/auth/me", headers={"Authorization": "Bearer not.a.token"})
    assert response.status_code == 401


def test_roles_are_enforced(api_client, database_session):
    claimant_id, _ = create_user(database_session, "claimant")
    adjuster_id, _ = create_user(database_session, "adjuster")
    assert api_client.get("/adjuster-only", headers=bearer_header(claimant_id)).status_code == 403
    assert api_client.get("/adjuster-only", headers=bearer_header(adjuster_id)).status_code == 200
    assert api_client.get("/claimant-only", headers=bearer_header(adjuster_id)).status_code == 403
    assert api_client.get("/claimant-only", headers=bearer_header(claimant_id)).status_code == 200


def test_five_failures_block_even_the_correct_password(api_client, database_session):
    _, email = create_user(database_session, "claimant")
    for _attempt in range(5):
        assert login(api_client, email, "wrong-password-1").status_code == 401
    assert login(api_client, email, DEMO_PASSWORD).status_code == 429


def test_successful_login_resets_the_email_failure_count(api_client, database_session):
    _, email = create_user(database_session, "claimant")
    for _attempt in range(4):
        login(api_client, email, "wrong-password-1")
    assert login(api_client, email, DEMO_PASSWORD).status_code == 200
    for _attempt in range(4):
        assert login(api_client, email, "wrong-password-1").status_code == 401


def test_register_creates_a_claimant_and_returns_a_working_token(api_client):
    email = f"new-{uuid.uuid4().hex[:8]}@example.com"
    response = api_client.post("/auth/register", json={"email": email, "password": DEMO_PASSWORD})
    assert response.status_code == 201
    token = response.json()["access_token"]
    me_response = api_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_response.json()["role"] == "claimant"


def test_register_rejects_a_role_field(api_client):
    response = api_client.post(
        "/auth/register",
        json={
            "email": f"sneaky-{uuid.uuid4().hex[:8]}@example.com",
            "password": DEMO_PASSWORD,
            "role": "adjuster",
        },
    )
    assert response.status_code == 422


def test_register_duplicate_email_is_409(api_client, database_session):
    _, email = create_user(database_session, "claimant")
    response = api_client.post("/auth/register", json={"email": email, "password": DEMO_PASSWORD})
    assert response.status_code == 409


def test_register_short_password_is_422(api_client):
    response = api_client.post(
        "/auth/register",
        json={"email": f"short-{uuid.uuid4().hex[:8]}@example.com", "password": "short"},
    )
    assert response.status_code == 422