from sqlalchemy import text
from sqlalchemy.orm import Session

from app.events import record_event

ALLOWED_TRANSITIONS = {
    "collecting": {"verifying"},
    "verifying": {"matched", "needs_documents"},
    "matched": {"calculated"},
    "calculated": {"reported"},
    "reported": {"under_review"},
    "under_review": {"approved", "partially_approved", "rejected", "needs_documents"},
    "needs_documents": {"collecting"},
    "approved": set(),
    "partially_approved": set(),
    "rejected": set(),
}

# Any move out of this state is a human decision
DECISION_SOURCE_STATE = "under_review"

CLAIMANT_ALLOWED_MOVES = {
    ("collecting", "verifying"),
    ("needs_documents", "collecting"),
}

KNOWN_ROLES = {"claimant", "system", "adjuster"}


class ClaimNotFoundError(Exception):
    pass


class InvalidTransitionError(Exception):
    pass


class PermissionDeniedError(Exception):
    pass


class ReasonRequiredError(Exception):
    pass


def transition_claim(
    database_session: Session,
    claim_id: str,
    new_state: str,
    acting_role: str,
    acting_user_id: str,
    reason: str | None = None,
) -> None:
    """The only way a claim's state may change. The caller commits."""
    current_state = database_session.execute(
        text("SELECT state FROM claims WHERE id = :claim_id FOR UPDATE"),
        {"claim_id": claim_id},
    ).scalar_one_or_none()

    if current_state is None:
        raise ClaimNotFoundError(claim_id)

    if new_state not in ALLOWED_TRANSITIONS.get(current_state, set()):
        raise InvalidTransitionError(f"{current_state} -> {new_state} is not allowed")

    if acting_role not in KNOWN_ROLES:
        raise PermissionDeniedError(f"unknown role: {acting_role}")

    is_human_decision = current_state == DECISION_SOURCE_STATE

    if is_human_decision and acting_role != "adjuster":
        raise PermissionDeniedError("only an adjuster can decide a claim")

    if acting_role == "claimant" and (current_state, new_state) not in CLAIMANT_ALLOWED_MOVES:
        raise PermissionDeniedError("claimants cannot make this change")

    if is_human_decision:
        if not reason or not reason.strip():
            raise ReasonRequiredError("a decision needs a reason")
        database_session.execute(
            text(
                """
                INSERT INTO decisions
                    (claim_id, decision, reason, decided_by, decided_by_role)
                VALUES
                    (:claim_id, :decision, :reason, :decided_by, :decided_by_role)
                """
            ),
            {
                "claim_id": claim_id,
                "decision": new_state,
                "reason": reason.strip(),
                "decided_by": acting_user_id,
                "decided_by_role": acting_role,
            },
        )

    database_session.execute(
        text("UPDATE claims SET state = :new_state, updated_at = now() WHERE id = :claim_id"),
        {"new_state": new_state, "claim_id": claim_id},
    )

    record_event(
        database_session,
        claim_id,
        "state_changed",
        {
            "from": current_state,
            "to": new_state,
            "by_role": acting_role,
            "by_user": acting_user_id,
            "reason": reason,
        },
    )