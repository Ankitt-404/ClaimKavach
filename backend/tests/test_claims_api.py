import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.claim_routes import router as claim_router
from app.api.dependencies import get_database_session
from app.auth import create_access_token, hash_password
from app.models import User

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
def claims_client(database_session):
    test_app = FastAPI()
    test_app.include_router(claim_router)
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


def create_claim_through_api(claims_client, user_id, policy_details) -> str:
    response = claims_client.post(
        "/claims", json=policy_details, headers=bearer_header(user_id)
    )
    assert response.status_code == 201
    return response.json()["claim_id"]


def test_create_claim_stores_the_logged_in_user_as_owner(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    stored_owner = database_session.execute(
        text("SELECT claimant_user_id FROM claims WHERE id = :claim_id"),
        {"claim_id": claim_id},
    ).scalar_one()
    assert stored_owner == user_id


def test_create_claim_with_wrong_details_is_400_and_generic(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    wrong_details = {**policy_details, "holder_name": "Somebody Else"}
    response = claims_client.post(
        "/claims", json=wrong_details, headers=bearer_header(user_id)
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "The details do not match our records."


def test_create_claim_rejects_an_owner_field_in_the_body(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    body = {**policy_details, "claimant_user_id": "someone-else"}
    response = claims_client.post("/claims", json=body, headers=bearer_header(user_id))
    assert response.status_code == 422


def test_create_claim_without_token_is_401(claims_client, policy_details):
    assert claims_client.post("/claims", json=policy_details).status_code == 401


def test_adjuster_cannot_create_a_claim(claims_client, database_session, policy_details):
    adjuster_id = create_user(database_session, "adjuster")
    response = claims_client.post(
        "/claims", json=policy_details, headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 403


def test_owner_can_read_the_claim_without_internal_fields(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.get(f"/claims/{claim_id}", headers=bearer_header(user_id))
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == claim_id
    assert body["state"] == "collecting"
    assert "claimant_user_id" not in body


def test_another_claimant_gets_404_not_403(claims_client, database_session, policy_details):
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)

    other_response = claims_client.get(
        f"/claims/{claim_id}", headers=bearer_header(other_id)
    )
    missing_response = claims_client.get(
        "/claims/not-a-real-id", headers=bearer_header(other_id)
    )
    assert other_response.status_code == 404
    assert other_response.json() == missing_response.json()


def test_adjuster_cannot_use_the_claimant_read_endpoint(
    claims_client, database_session, policy_details
):
    owner_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    response = claims_client.get(
        f"/claims/{claim_id}", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 403