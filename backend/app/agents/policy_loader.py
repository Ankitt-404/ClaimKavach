from decimal import Decimal

from sqlalchemy import text
from datetime import date
from app.agents.orchestrator import PolicyContext
from app.tools.verification import ExistingClaim, PolicyTerms

POLICY_QUERY = text("SELECT * FROM policies WHERE id = :policy_id")

EXISTING_CLAIMS_QUERY = text(
    """
    WITH latest_details AS (
        SELECT DISTINCT ON (claim_id, field_name) claim_id, field_name, field_value
        FROM claim_details
        ORDER BY claim_id, field_name, id DESC
    )
    SELECT incident.field_value AS incident_date, kind.field_value AS incident_type
    FROM claims
    JOIN latest_details AS incident
        ON incident.claim_id = claims.id AND incident.field_name = 'incident_date'
    JOIN latest_details AS kind
        ON kind.claim_id = claims.id AND kind.field_name = 'incident_type'
    WHERE claims.policy_id = :policy_id
      AND claims.id <> :claim_id
      AND claims.state NOT IN ('collecting', 'verifying')
    """
)


def load_policy_context(database_session, policy_id, claim_id) -> PolicyContext:
    policy = database_session.execute(POLICY_QUERY, {"policy_id": policy_id}).one()
    claim_rows = database_session.execute(
        EXISTING_CLAIMS_QUERY, {"policy_id": policy_id, "claim_id": claim_id}
    ).all()

    return PolicyContext(
        terms=PolicyTerms(
            policy.id,
            policy.vehicle_registration,
            policy.start_date,
            policy.end_date,
            policy.reporting_limit_days,
            Decimal(str(policy.police_report_threshold)),
        ),
        idv=Decimal(str(policy.idv)),
        vehicle_year=policy.vehicle_year,
        compulsory_deductible=Decimal(str(policy.compulsory_deductible)),
        voluntary_deductible=Decimal(str(policy.voluntary_deductible)),
        zero_depreciation_add_on=policy.zero_depreciation,
        # Not tracked in the database yet
        zero_depreciation_claims_used=0,
        depreciation_rates=policy.depreciation_rates,
        existing_claims=tuple(
            ExistingClaim(date.fromisoformat(row.incident_date), row.incident_type)
            for row in claim_rows
        ),
    )