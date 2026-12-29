from sqlalchemy import text
from app.agents.policy_loader import load_policy_context
from app.agents.orchestrator import RepairEstimate, build_calculation_input
# paste here the imports for build_claim_facts, load_current_details, load_policy_context
from app.estimates import ADJUSTER_ASSESSMENT, save_estimate
from app.events import record_event
from app.tools.calculation import calculate_payable
from app.claim_details import build_claim_facts, load_current_details

def assess_claim(database_session, claim_id, policy_id, adjuster_user_id, estimate_input):
    """Saves the adjuster's assessment and recomputes the payable amount.
    Code only, no model call. The caller commits."""
    parts = estimate_input.to_part_lines()
    save_estimate(
        database_session,
        claim_id,
        ADJUSTER_ASSESSMENT,
        adjuster_user_id,
        parts,
        estimate_input.labour_cost,
        estimate_input.salvage_value,
    )
    facts = build_claim_facts(load_current_details(database_session, claim_id))
    policy = load_policy_context(database_session, policy_id, claim_id)
    assessed_estimate = RepairEstimate(
        parts, estimate_input.labour_cost, estimate_input.salvage_value
    )
    calculation = calculate_payable(build_calculation_input(policy, facts, assessed_estimate))
    record_event(
        database_session,
        claim_id,
        "assessment_calculated",
        {
            "payable_amount": str(calculation.payable_amount),
            "is_total_loss": calculation.is_total_loss,
            "steps": [
                {
                    "label": step.label,
                    "amount": str(step.amount),
                    "rule": step.rule,
                    "clause_reference": step.clause_reference,
                }
                for step in calculation.steps
            ],
        },
    )
    return calculation


def load_latest_assessment(database_session, claim_id) -> dict | None:
    return database_session.execute(
        text(
            "SELECT payload FROM claim_events "
            "WHERE claim_id = :claim_id AND event_type = 'assessment_calculated' "
            "ORDER BY created_at DESC, id DESC LIMIT 1"
        ),
        {"claim_id": claim_id},
    ).scalar_one_or_none()