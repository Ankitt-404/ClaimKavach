from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.events import record_event
from app.tools.verification import ClaimFacts

ALLOWED_FIELDS = {
    "policy_id",
    "vehicle_registration",
    "incident_date",
    "reported_date",
    "incident_type",
    "location",
    "claimed_amount",
    "driver_licence_valid",
    "police_report_number",
    "third_party_injury",
}
VALID_SOURCE_TYPES = {"chat_message", "document", "adjuster", "system"}


class ClaimDetailError(Exception):
    pass


@dataclass(frozen=True)
class CurrentDetail:
    field_value: str
    source_type: str
    source_reference: str


def parse_boolean(raw_value: str) -> bool:
    lowered_value = raw_value.strip().lower()
    if lowered_value == "true":
        return True
    if lowered_value == "false":
        return False
    raise ValueError("expected 'true' or 'false'")


def parse_money(raw_value: str) -> Decimal:
    amount = Decimal(raw_value.strip())
    if amount < 0 or amount != amount.quantize(Decimal("0.01")):
        raise ValueError("expected a non-negative amount with at most 2 decimals")
    return amount


FIELD_PARSERS = {
    "incident_date": date.fromisoformat,
    "reported_date": date.fromisoformat,
    "claimed_amount": parse_money,
    "driver_licence_valid": parse_boolean,
    "third_party_injury": parse_boolean,
}


def parse_field_value(field_name: str, raw_value: str):
    parse_function = FIELD_PARSERS.get(field_name, str.strip)
    try:
        return parse_function(raw_value)
    except (ValueError, InvalidOperation) as parse_error:
        raise ClaimDetailError(f"invalid value for {field_name}: {parse_error}") from parse_error


def save_claim_detail(
    database_session: Session,
    claim_id: str,
    field_name: str,
    field_value: str,
    source_type: str,
    source_reference: str,
) -> int:
    """Records one collected field with its source. The caller commits."""
    if field_name not in ALLOWED_FIELDS:
        raise ClaimDetailError(f"unknown field: {field_name}")
    if source_type not in VALID_SOURCE_TYPES:
        raise ClaimDetailError(f"unknown source type: {source_type}")
    if not source_reference or not source_reference.strip():
        raise ClaimDetailError("every detail needs a source reference")
    parse_field_value(field_name, field_value)  # reject bad values before saving

    new_detail_id = database_session.execute(
        text(
            """
            INSERT INTO claim_details
                (claim_id, field_name, field_value, source_type, source_reference)
            VALUES (:claim_id, :field_name, :field_value, :source_type, :source_reference)
            RETURNING id
            """
        ),
        {
            "claim_id": claim_id,
            "field_name": field_name,
            "field_value": field_value.strip(),
            "source_type": source_type,
            "source_reference": source_reference.strip(),
        },
    ).scalar_one()

    record_event(
        database_session,
        claim_id,
        "detail_recorded",
        {
            "field": field_name,
            "value": field_value.strip(),
            "source_type": source_type,
            "source_reference": source_reference.strip(),
        },
    )
    return new_detail_id


def load_current_details(database_session: Session, claim_id: str) -> dict[str, CurrentDetail]:
    detail_rows = database_session.execute(
        text(
            """
            SELECT DISTINCT ON (field_name)
                   field_name, field_value, source_type, source_reference
            FROM claim_details
            WHERE claim_id = :claim_id
            ORDER BY field_name, id DESC
            """
        ),
        {"claim_id": claim_id},
    ).all()
    return {
        row.field_name: CurrentDetail(row.field_value, row.source_type, row.source_reference)
        for row in detail_rows
    }


def build_claim_facts(current_details: dict[str, CurrentDetail]) -> ClaimFacts:
    parsed_values = {
        field_name: parse_field_value(field_name, detail.field_value)
        for field_name, detail in current_details.items()
    }
    return ClaimFacts(**parsed_values)