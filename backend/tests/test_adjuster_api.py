import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.adjuster_routes import router as adjuster_router
from app.api.claim_routes import router as claim_router
from app.api.dependencies import get_database_session
from app.auth import create_access_token, hash_password
from app.models import User
from app.state_machine import transition_claim

POLICY_ID = "MOT-2026-0001"
DEMO_PASSWORD = "demo-password-123"


def bearer_header(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def create_user(database_session, role: str) -> str:
    user = User(
        email=f"{role}-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password(DEMO_PASSWORD),
        role=role,
    )
    database_session.add(user)
    database_session.commit()
    return user.id


@pytest.fixture
def adjuster_client(database_session):
    test_app = FastAPI()
    test_app.include_router(claim_router)
    test_app.include_router(adjuster_router)
    test_app.dependency_overrides[get_database_session] = lambda: database_session
    return TestClient(test_app)


@pytest.fixture
def policy_details(database_session):
    policy_row = database_session.execute(
        text("SELECT holder_name, vehicle_registration FROM policies WHERE id = :policy_id"),
        {"policy_id": POLICY_ID},
    ).one()
    return {
        "policy_id": POLICY_ID,
        "vehicle_registration": policy_row.vehicle_registration,
        "holder_name": policy_row.holder_name,
    }


def create_claim(adjuster_client, claimant_id, policy_details) -> str:
    response = adjuster_client.post(
        "/claims", json=policy_details, headers=bearer_header(claimant_id)
    )
    assert response.status_code == 201
    return response.json()["claim_id"]


def move_to_under_review(database_session, claim_id: str) -> None:
    for new_state in ("verifying", "matched", "calculated", "reported", "under_review"):
        transition_claim(database_session, claim_id, new_state, "system", "test")
    database_session.commit()


def test_queue_requires_a_token(adjuster_client):
    assert adjuster_client.get("/adjuster/claims").status_code == 401


def test_claimant_cannot_see_the_queue(adjuster_client, database_session):
    claimant_id = create_user(database_session, "claimant")
    response = adjuster_client.get("/adjuster/claims", headers=bearer_header(claimant_id))
    assert response.status_code == 403


def test_queue_lists_only_claims_waiting_for_review(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    waiting_claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    still_collecting_claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, waiting_claim_id)

    response = adjuster_client.get(
        "/adjuster/claims?limit=200", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 200
    listed_ids = [item["id"] for item in response.json()]
    assert waiting_claim_id in listed_ids
    assert still_collecting_claim_id not in listed_ids