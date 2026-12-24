from datetime import date, datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.claim_details import save_claim_detail
from app.events import record_event
from app.tools.verification import normalize_registration


class IdentityVerificationError(Exception):
    pass


def _normalize_name(name: str) -> str:
    return " ".join(name.casefold().split())


def start_claim(
    database_session: Session,
    policy_id: str,
    vehicle_registration: str,
    holder_name: str,
    reported_on: date | None = None,
    claimant_user_id: str | None =None,
) -> str:
    """Verifies identity, then creates the claim. The caller commits."""
    policy_row = database_session.execute(
        text(
            "SELECT id, holder_name, vehicle_registration FROM policies WHERE id = :policy_id"
        ),
        {"policy_id": policy_id.strip().upper()},
    ).one_or_none()

    details_match = (
        policy_row is not None
        and normalize_registration(policy_row.vehicle_registration)
        == normalize_registration(vehicle_registration)
        and _normalize_name(policy_row.holder_name) == _normalize_name(holder_name)
    )
    if not details_match:
        # One generic message: never reveal which detail was wrong
        raise IdentityVerificationError("The details do not match our records.")

    claim_id = database_session.execute(
        text(
            "INSERT INTO claims (policy_id, claimant_user_id) "
            "VALUES (:policy_id, :claimant_user_id) RETURNING id"
        ),
        {"policy_id": policy_row.id, "claimant_user_id": claimant_user_id},
        ).scalar_one()

    record_event(
        database_session,
        claim_id,
        "identity_verified",
        {
            "policy_id": policy_row.id,
            "checked": ["policy_id", "vehicle_registration", "holder_name"],
        },
    )
    report_date = reported_on or datetime.now(timezone.utc).date()
    for field_name, field_value in (
        ("policy_id", policy_row.id),
        ("vehicle_registration", policy_row.vehicle_registration),
        ("reported_date", report_date.isoformat()),
    ):
        save_claim_detail(
            database_session, claim_id, field_name, field_value, "system", "identity_check"
        )
    return claim_id