import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.claim_details import CurrentDetail
from app.api.adjuster_routes import router as adjuster_router
from app.api.claim_routes import router as claim_router
from app.api.dependencies import get_database_session
from app.auth import create_access_token, hash_password
from app.models import User
from app.state_machine import transition_claim
from app.events import record_event
from decimal import Decimal
from app.pdf_text import extract_pdf_text

from app.estimates import ADJUSTER_ASSESSMENT, GARAGE_ESTIMATE, load_latest_estimate, save_estimate
from app.tools.calculation import PartLine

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

ASSESSMENT_BODY = {
    "parts": [{"description": "front bumper", "part_type": "fibre_plastic", "cost": "20000.00"}],
    "labour_cost": "10000.00",
}


def test_claimant_cannot_post_an_assessment(adjuster_client, database_session, policy_details):
    claimant_id = create_user(database_session, "claimant")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/estimate",
        json=ASSESSMENT_BODY,
        headers=bearer_header(claimant_id),
    )
    assert response.status_code == 403


def test_assessment_on_an_unknown_claim_is_404(adjuster_client, database_session):
    adjuster_id = create_user(database_session, "adjuster")
    response = adjuster_client.post(
        f"/adjuster/claims/{uuid.uuid4()}/estimate",
        json=ASSESSMENT_BODY,
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 404


def test_assessment_before_the_claim_is_under_review_is_409(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/estimate",
        json=ASSESSMENT_BODY,
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 409


def test_adjuster_assessment_overrides_the_garage_estimate(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    garage_parts = (PartLine("front bumper", "fibre_plastic", Decimal("50000.00")),)
    assessed_parts = (PartLine("front bumper", "fibre_plastic", Decimal("20000.00")),)
    save_estimate(
        database_session, claim_id, ADJUSTER_ASSESSMENT, adjuster_id,
        assessed_parts, Decimal("5000.00"), Decimal("0"),
    )
    save_estimate(
        database_session, claim_id, GARAGE_ESTIMATE, claimant_id,
        garage_parts, Decimal("10000.00"), Decimal("0"),
    )
    database_session.commit()
    stored_estimate = load_latest_estimate(database_session, claim_id)
    # the garage estimate was saved later, but the assessment still wins
    assert stored_estimate.source == ADJUSTER_ASSESSMENT
    assert stored_estimate.estimate.parts[0].cost == Decimal("20000.00")
    assert stored_estimate.estimate.labour_cost == Decimal("5000.00")

ACCIDENT_DETAILS = {
    "policy_id": "MOT-2026-0001",
    "vehicle_registration": "DL-01-AB-1234",
    "incident_date": "2026-12-21",
    "reported_date": "2026-12-22",
    "incident_type": "accident",
    "location": "Delhi",
    "claimed_amount": "40000",
    "driver_licence_valid": "true",
    "third_party_injury": "false",
}


def test_assessment_returns_the_payable_amount_and_shows_on_the_detail(
    adjuster_client, database_session, policy_details, monkeypatch
):
    details = {
        name: CurrentDetail(value, "system", "test") for name, value in ACCIDENT_DETAILS.items()
    }
    monkeypatch.setattr("app.assessment.load_current_details", lambda *args: details)
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    headers = bearer_header(adjuster_id)

    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/estimate", json=ASSESSMENT_BODY, headers=headers
    )

    assert response.status_code == 201
    assessment = response.json()
    assert assessment["source"] == "adjuster_assessment"
    assert Decimal(assessment["payable_amount"]) > 0
    stored_row = database_session.execute(
        text("SELECT source, created_by FROM repair_estimates WHERE claim_id = :claim_id"),
        {"claim_id": claim_id},
    ).one()
    assert stored_row.source == "adjuster_assessment"
    assert stored_row.created_by == adjuster_id

    detail = adjuster_client.get(f"/adjuster/claims/{claim_id}", headers=headers)
    assert detail.status_code == 200
    shown = detail.json()["assessment"]
    assert Decimal(shown["payable_amount"]) == Decimal(assessment["payable_amount"])
    assert len(shown["steps"]) > 0

def record_decision(adjuster_client, claim_id, adjuster_id, reason):
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/decision",
        json={"decision": "approved", "reason": reason},
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 200


def test_decision_report_needs_a_final_decision(adjuster_client, database_session, policy_details):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    response = adjuster_client.get(
        f"/adjuster/claims/{claim_id}/decision-report.pdf", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 409


def test_decision_report_is_404_for_unknown_claims_and_403_for_claimants(
    adjuster_client, database_session
):
    adjuster_id = create_user(database_session, "adjuster")
    claimant_id = create_user(database_session, "claimant")
    unknown_url = f"/adjuster/claims/{uuid.uuid4()}/decision-report.pdf"
    assert adjuster_client.get(unknown_url, headers=bearer_header(adjuster_id)).status_code == 404
    assert adjuster_client.get(unknown_url, headers=bearer_header(claimant_id)).status_code == 403


def test_decision_report_shows_the_decision_reason_and_assessed_amount(
    adjuster_client, database_session, policy_details, monkeypatch
):
    details = {
        name: CurrentDetail(value, "system", "test") for name, value in ACCIDENT_DETAILS.items()
    }
    monkeypatch.setattr("app.assessment.load_current_details", lambda *args: details)
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    headers = bearer_header(adjuster_id)
    assessment = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/estimate", json=ASSESSMENT_BODY, headers=headers
    ).json()
    record_decision(adjuster_client, claim_id, adjuster_id, "Repair estimate verified.")

    response = adjuster_client.get(
        f"/adjuster/claims/{claim_id}/decision-report.pdf", headers=headers
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    report_text = extract_pdf_text(response.content)
    assert "Approved" in report_text
    assert "Repair estimate verified." in report_text
    assert f"{Decimal(assessment['payable_amount']):,.2f}" in report_text


def test_decision_report_survives_markup_in_the_reason(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    record_decision(adjuster_client, claim_id, adjuster_id, "<b>bold <unclosed & more")
    response = adjuster_client.get(
        f"/adjuster/claims/{claim_id}/decision-report.pdf", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 200
    assert "<unclosed" in extract_pdf_text(response.content)

def test_decision_report_drops_outdated_estimate_notes_once_assessed(
    adjuster_client, database_session, policy_details, monkeypatch
):
    details = {
        name: CurrentDetail(value, "system", "test") for name, value in ACCIDENT_DETAILS.items()
    }
    monkeypatch.setattr("app.assessment.load_current_details", lambda *args: details)
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    record_event(
        database_session,
        claim_id,
        "report_compiled",
        {
            "lines": [
                {"text": "Payable amount not calculated: no itemised repair estimate.",
                 "source_ids": ["N1"]},
                {"text": "Reported within limit: passed", "source_ids": ["V1"]},
            ],
            "sources": {"N1": "Payable amount not calculated.", "V1": "Check passed"},
            "rejected": [],
            "failure_reason": None,
        },
    )
    headers = bearer_header(adjuster_id)
    adjuster_client.post(
        f"/adjuster/claims/{claim_id}/estimate", json=ASSESSMENT_BODY, headers=headers
    )
def record_decision(adjuster_client, claim_id, adjuster_id, reason, decision="approved"):
    response = adjuster_client.post(
        f"/adjuster/claims/{claim_id}/decision",
        json={"decision": decision, "reason": reason},
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 200

def test_rejection_report_states_the_grounds_and_no_payable_amount(
    adjuster_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim(adjuster_client, claimant_id, policy_details)
    move_to_under_review(database_session, claim_id)
    record_event(
        database_session,
        claim_id,
        "claim_verified",
        {"failed": [{"name": "reported_within_limit", "reason": "reported after 10 days (limit 7)"}]},
    )
    record_decision(
        adjuster_client, claim_id, adjuster_id, "Late reporting.", decision="rejected"
    )
    response = adjuster_client.get(
        f"/adjuster/claims/{claim_id}/decision-report.pdf", headers=bearer_header(adjuster_id)
    )
    report_text = extract_pdf_text(response.content)
    assert "Rejected" in report_text
    assert "Grounds for rejection" in report_text
    assert "reported after 10 days" in report_text
    assert "No amount is payable" in report_text
    assert "INR" not in report_text

