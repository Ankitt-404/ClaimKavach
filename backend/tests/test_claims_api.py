import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.agents.conversation import AgentReply
from app.api.dependencies import get_llm_client
from app.llm.client import SpendCapExceededError, LlmUnavailableError
from app.api.claim_routes import router as claim_router
from app.api.dependencies import get_database_session
from app.auth import create_access_token, hash_password
from app.models import User
from app.state_machine import transition_claim
from io import BytesIO
from app.events import record_event
from reportlab.pdfgen import canvas

from app.agents.estimate_reader import EstimateReading, ReadPartLine
from app.api.dependencies import get_llm_client

POLICY_ID = "MOT-2026-0001"
DEMO_PASSWORD = "demo-password-123"
ESTIMATE_BODY = {
    "parts": [{"description": "front bumper", "part_type": "fibre_plastic", "cost": "25000.00"}],
    "labour_cost": "15000.00",
}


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
    test_app.dependency_overrides[get_llm_client] = lambda: object()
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

def make_fake_reply() -> AgentReply:
        return AgentReply(
        reply_text="Thanks, noted.",
        citation_clause_number=None,
        saved_fields=("incident_type",),
        rejected_fields=("policy_id",),
        missing_fields=("incident_date",),
        used_fallback=False,
        needs_human=False,
    )


def test_owner_message_returns_reply_without_internal_fields(
    claims_client, database_session, policy_details, monkeypatch
):
    monkeypatch.setattr(
        "app.api.claim_routes.handle_claimant_message",
        lambda *arguments, **keyword_arguments: make_fake_reply(),
    )
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/messages",
        json={"message": "I hit a pole yesterday"},
        headers=bearer_header(user_id),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["reply_text"] == "Thanks, noted."
    assert body["saved_fields"] == ["incident_type"]
    assert "rejected_fields" not in body
    assert "fallback_reason" not in body


def test_message_to_another_users_claim_is_404_and_agent_not_called(
    claims_client, database_session, policy_details, monkeypatch
):
    agent_calls = []
    monkeypatch.setattr(
        "app.api.claim_routes.handle_claimant_message",
        lambda *arguments, **keyword_arguments: agent_calls.append(1),
    )
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/messages",
        json={"message": "hello"},
        headers=bearer_header(other_id),
    )
    assert response.status_code == 404
    assert agent_calls == []


def test_adjuster_cannot_send_claimant_messages(
    claims_client, database_session, policy_details
):
    owner_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/messages",
        json={"message": "hello"},
        headers=bearer_header(adjuster_id),
    )
    assert response.status_code == 403


def test_blank_message_from_the_agent_is_422(
    claims_client, database_session, policy_details, monkeypatch
):
    def raise_empty(*arguments, **keyword_arguments):
        raise ValueError("empty message")

    monkeypatch.setattr("app.api.claim_routes.handle_claimant_message", raise_empty)
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/messages",
        json={"message": "   "},
        headers=bearer_header(user_id),
    )
    assert response.status_code == 422


def test_spend_cap_becomes_429(claims_client, database_session, policy_details, monkeypatch):
    def raise_cap(*arguments, **keyword_arguments):
        raise SpendCapExceededError("daily call cap reached")

    monkeypatch.setattr("app.api.claim_routes.handle_claimant_message", raise_cap)
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/messages",
        json={"message": "hello"},
        headers=bearer_header(user_id),
    )
    assert response.status_code == 429


def test_message_body_rejects_extra_fields(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/messages",
        json={"message": "hello", "claim_state": "approved"},
        headers=bearer_header(user_id),
    )
    assert response.status_code == 422

def test_owner_submit_returns_the_outcome(
    claims_client, database_session, policy_details, monkeypatch
):
    monkeypatch.setattr(
        "app.api.claim_routes.submit_claim",
        lambda *arguments, **keyword_arguments: {"outcome": "under_review"},
    )
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/submit", headers=bearer_header(user_id)
    )
    assert response.status_code == 200
    assert response.json()["outcome"] == "under_review"


def test_submit_with_missing_information_is_409(
    claims_client, database_session, policy_details, monkeypatch
):
    monkeypatch.setattr(
        "app.api.claim_routes.submit_claim",
        lambda *arguments, **keyword_arguments: {"outcome": "needs_information"},
    )
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/submit", headers=bearer_header(user_id)
    )
    assert response.status_code == 409


def test_submit_on_another_users_claim_is_404_and_pipeline_not_run(
    claims_client, database_session, policy_details, monkeypatch
):
    pipeline_calls = []
    monkeypatch.setattr(
        "app.api.claim_routes.submit_claim",
        lambda *arguments, **keyword_arguments: pipeline_calls.append(1),
    )
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/submit", headers=bearer_header(other_id)
    )
    assert response.status_code == 404
    assert pipeline_calls == []


def test_adjuster_cannot_submit(claims_client, database_session, policy_details):
    owner_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/submit", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 403


def test_submit_maps_spend_cap_to_429_and_outage_to_503(
    claims_client, database_session, policy_details, monkeypatch
):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)

    def raise_cap(*arguments, **keyword_arguments):
        raise SpendCapExceededError("daily call cap reached")

    def raise_outage(*arguments, **keyword_arguments):
        raise LlmUnavailableError("provider down")

    monkeypatch.setattr("app.api.claim_routes.submit_claim", raise_cap)
    assert claims_client.post(
        f"/claims/{claim_id}/submit", headers=bearer_header(user_id)
    ).status_code == 429

    monkeypatch.setattr("app.api.claim_routes.submit_claim", raise_outage)
    assert claims_client.post(
        f"/claims/{claim_id}/submit", headers=bearer_header(user_id)
    ).status_code == 503


def move_to_needs_documents(database_session, claim_id, adjuster_id):
    for new_state in ("verifying", "matched", "calculated", "reported", "under_review"):
        transition_claim(database_session, claim_id, new_state, "system", "test")
    transition_claim(
        database_session,
        claim_id,
        "needs_documents",
        "adjuster",
        adjuster_id,
        reason="Please send the garage estimate.",
    )
    database_session.commit()


def test_claimant_sees_the_request_and_can_reopen(
    claims_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, claimant_id, policy_details)
    move_to_needs_documents(database_session, claim_id, adjuster_id)
    headers = bearer_header(claimant_id)

    waiting = claims_client.get(f"/claims/{claim_id}", headers=headers).json()
    assert waiting["state"] == "needs_documents"
    assert waiting["message_from_adjuster"] == "Please send the garage estimate."

    reopen_response = claims_client.post(f"/claims/{claim_id}/reopen", headers=headers)
    assert reopen_response.status_code == 200
    reopened = claims_client.get(f"/claims/{claim_id}", headers=headers).json()
    assert reopened["state"] == "collecting"
    assert reopened["message_from_adjuster"] is None


def test_another_claimant_cannot_reopen(claims_client, database_session, policy_details):
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    move_to_needs_documents(database_session, claim_id, adjuster_id)
    response = claims_client.post(
        f"/claims/{claim_id}/reopen", headers=bearer_header(other_id)
    )
    assert response.status_code == 404


def test_reopen_on_a_collecting_claim_is_409(
    claims_client, database_session, policy_details
):
    claimant_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, claimant_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/reopen", headers=bearer_header(claimant_id)
    )
    assert response.status_code == 409


def test_adjuster_cannot_reopen(claims_client, database_session, policy_details):
    claimant_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, claimant_id, policy_details)
    move_to_needs_documents(database_session, claim_id, adjuster_id)
    response = claims_client.post(
        f"/claims/{claim_id}/reopen", headers=bearer_header(adjuster_id)
    )
    assert response.status_code == 403

def test_claimant_lists_only_their_own_claims(
    claims_client, database_session, policy_details
):
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    own_claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    other_claim_id = create_claim_through_api(claims_client, other_id, policy_details)
    response = claims_client.get("/claims", headers=bearer_header(owner_id))
    assert response.status_code == 200
    listed_ids = [item["id"] for item in response.json()]
    assert own_claim_id in listed_ids
    assert other_claim_id not in listed_ids




def test_owner_saves_a_garage_estimate(claims_client, database_session, policy_details):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = claims_client.post(
        f"/claims/{claim_id}/estimate", json=ESTIMATE_BODY, headers=bearer_header(user_id)
    )
    assert response.status_code == 201
    assert response.json()["source"] == "garage_estimate"
    assert response.json()["parts_total"] == "25000.00"
    stored_row = database_session.execute(
        text("SELECT source, created_by FROM repair_estimates WHERE claim_id = :claim_id"),
        {"claim_id": claim_id},
    ).one()
    assert stored_row.source == "garage_estimate"
    assert stored_row.created_by == user_id


def test_estimate_rejects_unknown_part_type_and_a_source_field(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    headers = bearer_header(user_id)
    url = f"/claims/{claim_id}/estimate"
    bad_part_body = {
        **ESTIMATE_BODY,
        "parts": [{"description": "x", "part_type": "unobtainium", "cost": "10.00"}],
    }
    assert claims_client.post(url, json=bad_part_body, headers=headers).status_code == 422
    with_source = {**ESTIMATE_BODY, "source": "adjuster_assessment"}
    assert claims_client.post(url, json=with_source, headers=headers).status_code == 422


def test_estimate_on_another_users_claim_is_404_and_adjuster_is_403(
    claims_client, database_session, policy_details
):
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    url = f"/claims/{claim_id}/estimate"
    assert claims_client.post(
        url, json=ESTIMATE_BODY, headers=bearer_header(other_id)
    ).status_code == 404
    assert claims_client.post(
        url, json=ESTIMATE_BODY, headers=bearer_header(adjuster_id)
    ).status_code == 403


def test_estimate_after_the_claim_left_collecting_is_409(
    claims_client, database_session, policy_details
):
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    transition_claim(database_session, claim_id, "verifying", "system", "test")
    database_session.commit()
    response = claims_client.post(
        f"/claims/{claim_id}/estimate", json=ESTIMATE_BODY, headers=bearer_header(user_id)
    )
    assert response.status_code == 409

def build_estimate_pdf(lines: list[str]) -> bytes:
    buffer = BytesIO()
    pdf_canvas = canvas.Canvas(buffer)
    for line_number, line in enumerate(lines):
        pdf_canvas.drawString(72, 750 - 20 * line_number, line)
    pdf_canvas.showPage()
    pdf_canvas.save()
    return buffer.getvalue()


class FakeEstimateReader:
    def __init__(self, reading: EstimateReading):
        self.reading = reading

    def complete_structured(self, database_session, claim_id, messages, output_model):
        return self.reading


def use_fake_reader(claims_client, reading: EstimateReading) -> None:
    claims_client.app.dependency_overrides[get_llm_client] = lambda: FakeEstimateReader(reading)


ESTIMATE_PDF_LINES = [
    "Garage estimate for vehicle DL-01-AB-1234",
    "Front bumper replacement 25000.00",
    "Labour charges 15000.00",
]
BUMPER_READING = EstimateReading(
    parts=[
        ReadPartLine(
            description="Front bumper replacement",
            part_type="fibre_plastic",
            amount_as_printed="25000.00",
        )
    ],
    labour_as_printed="15000.00",
)


def upload_estimate(claims_client, claim_id, user_id, pdf_bytes):
    return claims_client.post(
        f"/claims/{claim_id}/estimate/draft",
        files={"estimate_pdf": ("estimate.pdf", pdf_bytes, "application/pdf")},
        headers=bearer_header(user_id),
    )


def test_uploaded_estimate_returns_a_draft_and_saves_nothing(
    claims_client, database_session, policy_details
):
    use_fake_reader(claims_client, BUMPER_READING)
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = upload_estimate(
        claims_client, claim_id, user_id, build_estimate_pdf(ESTIMATE_PDF_LINES)
    )
    assert response.status_code == 200
    draft = response.json()
    assert draft["parts"][0]["cost"] == "25000.00"
    assert draft["labour_cost"] == "15000.00"
    assert draft["rejected_line_count"] == 0
    saved_count = database_session.execute(
        text("SELECT count(*) FROM repair_estimates WHERE claim_id = :claim_id"),
        {"claim_id": claim_id},
    ).scalar()
    assert saved_count == 0


def test_non_pdf_upload_is_422(claims_client, database_session, policy_details):
    use_fake_reader(claims_client, BUMPER_READING)
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    response = upload_estimate(claims_client, claim_id, user_id, b"not a pdf at all")
    assert response.status_code == 422


def test_draft_on_another_users_claim_is_404_and_adjuster_is_403(
    claims_client, database_session, policy_details
):
    use_fake_reader(claims_client, BUMPER_READING)
    owner_id = create_user(database_session, "claimant")
    other_id = create_user(database_session, "claimant")
    adjuster_id = create_user(database_session, "adjuster")
    claim_id = create_claim_through_api(claims_client, owner_id, policy_details)
    pdf_bytes = build_estimate_pdf(ESTIMATE_PDF_LINES)
    assert upload_estimate(claims_client, claim_id, other_id, pdf_bytes).status_code == 404
    assert upload_estimate(claims_client, claim_id, adjuster_id, pdf_bytes).status_code == 403


def test_draft_after_the_claim_left_collecting_is_409(
    claims_client, database_session, policy_details
):
    use_fake_reader(claims_client, BUMPER_READING)
    user_id = create_user(database_session, "claimant")
    claim_id = create_claim_through_api(claims_client, user_id, policy_details)
    transition_claim(database_session, claim_id, "verifying", "system", "test")
    database_session.commit()
    response = upload_estimate(
        claims_client, claim_id, user_id, build_estimate_pdf(ESTIMATE_PDF_LINES)
    )
    assert response.status_code == 409