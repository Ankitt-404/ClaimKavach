from sqlalchemy import text

from app.agents.orchestrator import run_claim_pipeline
from app.agents.policy_loader import load_policy_context
from app.estimates import GARAGE_ESTIMATE, load_latest_estimate

def load_claimant_messages(database_session, claim_id: str) -> list[str]:
    return list(
        database_session.execute(
            text(
                "SELECT payload->>'text' FROM claim_events "
                "WHERE claim_id = :claim_id AND event_type = 'claimant_message' "
                "ORDER BY created_at, id"
            ),
            {"claim_id": claim_id},
        ).scalars()
    )


from app.estimates import GARAGE_ESTIMATE, load_latest_estimate


def submit_claim(database_session, llm_client, claim_id: str, policy_id: str) -> dict:
    """Runs the pipeline on a collecting claim. The caller commits."""
    stored_estimate = load_latest_estimate(database_session, claim_id)
    return run_claim_pipeline(
        database_session,
        llm_client,
        claim_id,
        load_policy_context(database_session, policy_id, claim_id),
        load_claimant_messages(database_session, claim_id),
        estimate=stored_estimate.estimate if stored_estimate else None,
        estimate_is_provisional=bool(
            stored_estimate and stored_estimate.source == GARAGE_ESTIMATE
        ),
    )