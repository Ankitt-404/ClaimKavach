import pytest
from sqlalchemy import text

from app.state_machine import (
    InvalidTransitionError,
    PermissionDeniedError,
    ReasonRequiredError,
    transition_claim,
)

PATH_TO_UNDER_REVIEW = [
    "verifying",
    "matched",
    "calculated",
    "reported",
    "under_review",
]


def create_claim(database_session) -> str:
    return database_session.execute(
        text("INSERT INTO claims (policy_id) VALUES ('MOT-2026-0001') RETURNING id")
    ).scalar_one()


def move_claim_to_under_review(database_session) -> str:
    claim_id = create_claim(database_session)
    for next_state in PATH_TO_UNDER_REVIEW:
        transition_claim(database_session, claim_id, next_state, "system", "pipeline")
    return claim_id


def test_valid_transition_works(database_session):
    claim_id = create_claim(database_session)
    transition_claim(database_session, claim_id, "verifying", "claimant", "customer-1")
    current_state = database_session.execute(
        text("SELECT state FROM claims WHERE id = :claim_id"), {"claim_id": claim_id}
    ).scalar_one()
    assert current_state == "verifying"


def test_skipping_states_is_rejected(database_session):
    claim_id = create_claim(database_session)
    with pytest.raises(InvalidTransitionError):
        transition_claim(database_session, claim_id, "approved", "adjuster", "adjuster-1", "ok")


def test_claimant_cannot_approve(database_session):
    claim_id = move_claim_to_under_review(database_session)
    with pytest.raises(PermissionDeniedError):
        transition_claim(database_session, claim_id, "approved", "claimant", "customer-1", "pay me")


def test_system_cannot_approve(database_session):
    claim_id = move_claim_to_under_review(database_session)
    with pytest.raises(PermissionDeniedError):
        transition_claim(database_session, claim_id, "approved", "system", "pipeline", "auto")


def test_decision_without_reason_is_rejected(database_session):
    claim_id = move_claim_to_under_review(database_session)
    with pytest.raises(ReasonRequiredError):
        transition_claim(database_session, claim_id, "rejected", "adjuster", "adjuster-1", "   ")


def test_adjuster_decision_saves_decision_row(database_session):
    claim_id = move_claim_to_under_review(database_session)
    transition_claim(
        database_session, claim_id, "approved", "adjuster", "adjuster-1", "Documents verified"
    )
    saved_decision = database_session.execute(
        text("SELECT decision, reason FROM decisions WHERE claim_id = :claim_id"),
        {"claim_id": claim_id},
    ).one()
    assert saved_decision.decision == "approved"
    assert saved_decision.reason == "Documents verified"


def test_every_transition_writes_an_event(database_session):
    claim_id = move_claim_to_under_review(database_session)
    event_count = database_session.execute(
        text(
            "SELECT COUNT(*) FROM claim_events "
            "WHERE claim_id = :claim_id AND event_type = 'state_changed'"
        ),
        {"claim_id": claim_id},
    ).scalar_one()
    assert event_count == len(PATH_TO_UNDER_REVIEW)