from sqlalchemy import text

from app.agents.orchestrator import run_claim_pipeline
from app.agents.policy_loader import load_policy_context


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


def submit_claim(database_session, llm_client, claim_id: str, policy_id: str) -> dict:
    """Runs the pipeline on a collecting claim. The caller commits."""
    return run_claim_pipeline(
        database_session,
        llm_client,
        claim_id,
        load_policy_context(database_session, policy_id, claim_id),
        load_claimant_messages(database_session, claim_id),
        estimate=None,
    )