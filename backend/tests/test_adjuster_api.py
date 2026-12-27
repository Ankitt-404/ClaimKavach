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
from app.events import record_event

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

def test_decision_records_state_reason_and_decider(
    adjuster_client, database_session, policy_details
    ):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)

    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/decision",
        json={"decision": "approved", "reason": "All checks passed."},
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 200
    assert response.json()["state"] == "approved"
    decision_row = database_session.execute(
        text("SELECT decision, reason, decided_by FROM decisions WHERE claim_id = :claim_id"),
        {"claim_id": claim_id},
    ).one()
    assert decision_row.decision == "approved"
    assert decision_row.reason == "All checks passed."
    assert decision_row.decided_by == adjuster_id


def test_blank_reason_is_rejected(adjuster_client, database_session, policy_details):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/decision",
        json={"decision": "rejected", "reason": "   "},
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 422


def test_claimant_cannot_decide(adjuster_client, database_session, policy_details):
    claimant_id = create_user(database_session, "claimant")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/decision",
        json={"decision": "approved", "reason": "I deserve it"},
        headers=bearer_header(claimant_id),
    )
    assert response.status_code == 403


def test_decision_on_a_claim_not_under_review_is_409(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/decision",
        json={"decision": "approved", "reason": "Too early"},
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 409


def test_a_decided_claim_cannot_be_decided_twice(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    decision_url = f"/adjuster/claims/{claim_id}/decision"
    first = adjuster_client.post(
        decision_url,
        json={"decision": "rejected", "reason": "Policy expired."},
        headers=bearer_header(adjuster_id),
    )
    second = adjuster_client.post(
        decision_url,
        json={"decision": "approved", "reason": "Changed my mind."},
        headers=bearer_header(adjuster_id),
    )
    assert first.status_code == 200
    assert second.status_code == 409


def test_decision_rejects_unknown_values_and_extra_fields(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    decision_url = f"/adjuster/claims/{claim_id}/decision"
    headers = bearer_header(adjuster_id)
    assert adjuster_client.post(
        decision_url, json={"decision": "paid", "reason": "x"}, headers=headers
    ).status_code == 422
    assert adjuster_client.post(
        decision_url,
        json={"decision": "approved", "reason": "x", "amount": "99999"},
        headers=headers,
    ).status_code == 422


def test_detail_shows_report_and_conversation_to_the_adjuster_only(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    record_event(database_session, claim_id, "claimant_message", {"text": "I hit a pole"})
    record_event(database_session, claim_id, "agent_reply", {"text": "Thanks, noted."})
    record_event(
        database_session,
        claim_id,
        "report_compiled",
        {
            "sources": {"S1": "Licence was valid."},
            "lines": [{"text": "Licence valid.", "source_ids": ["S1"]}],
            "rejected": [],
            "failure_reason": None,
        },
    )
    database_session.commit()

    response = adjuster_client.get(
        f"/adjuster/claims/{claim_id}", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["report"]["lines"][0]["source_ids"] == ["S1"]
    assert body["report"]["sources"]["S1"] == "Licence was valid."
    assert [turn["speaker"] for turn in body["conversation"]] == ["claimant", "assistant"]

    claimant_response = adjuster_client.get(
        f"/adjuster/claims/{claim_id}", headers=bearer_header(claimant_id)
    )
    assert claimant_response.status_code == 403