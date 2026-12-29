from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import text

from app.agents.policy_check import check_claim_against_policy
from app.agents.report import ReportSource, build_sources, create_report
from app.claim_details import build_claim_facts, load_current_details
from app.events import record_event
from app.state_machine import transition_claim
from app.tools.calculation import CalculationInput, PartLine, calculate_payable
from app.tools.flags import evaluate_flags
from app.tools.verification import ExistingClaim, PolicyTerms, verify_claim

SYSTEM_USER = "orchestrator"


@dataclass(frozen=True)
class PolicyContext:
    terms: PolicyTerms
    idv: Decimal
    vehicle_year: int
    compulsory_deductible: Decimal
    voluntary_deductible: Decimal
    zero_depreciation_add_on: bool
    zero_depreciation_claims_used: int
    depreciation_rates: dict
    existing_claims: tuple[ExistingClaim, ...] = ()


@dataclass(frozen=True)
class RepairEstimate:
    parts: tuple[PartLine, ...]
    labour_cost: Decimal
    salvage_value: Decimal = Decimal("0.00")


class PipelineState(TypedDict, total=False):
    outcome: str
    details: dict
    facts: object
    verification: object
    policy_result: object
    calculation: object
    flags: tuple
    report_result: object


def load_exclusion_numbers(database_session, policy_id):
    return frozenset(
        database_session.execute(
            text(
                "SELECT clause_number FROM policy_clauses "
                "WHERE policy_id = :policy_id AND is_exclusion"
            ),
            {"policy_id": policy_id},
        ).scalars()
    )


def run_claim_pipeline(
    database_session,
    llm_client,
    claim_id,
    policy: PolicyContext,
    claimant_messages: list[str],
    estimate: RepairEstimate | None = None,
    estimate_is_provisional: bool =False,
):
    """Runs a collecting claim up to under_review. The caller commits."""

    def move(new_state):
        transition_claim(database_session, claim_id, new_state, "system", SYSTEM_USER)

    def verify_step(state):
        move("verifying")
        current_details = load_current_details(database_session, claim_id)
        facts = build_claim_facts(current_details)
        verification = verify_claim(policy.terms, facts, list(policy.existing_claims))
        record_event(
            database_session,
            claim_id,
            "claim_verified",
            {
                "failed": [
                    {"name": check.name, "reason": check.reason}
                    for check in verification.failed_checks
                ]
            },
        )
        outcome = "verified"
        if any(check.kind == "missing_information" for check in verification.failed_checks):
            move("needs_documents")
            move("collecting")
            outcome = "needs_information"
        return {
            "outcome": outcome,
            "details": {name: detail.field_value for name, detail in current_details.items()},
            "facts": facts,
            "verification": verification,
        }

    def policy_step(state):
        policy_result = check_claim_against_policy(
            database_session,
            llm_client,
            claim_id,
            policy.terms.policy_id,
            state["details"],
            claimant_messages,
        )
        move("matched")
        return {"policy_result": policy_result}

    def calculation_step(state):
        facts = state["facts"]
        calculation = None
        # Theft settles on IDV, so it needs no repair estimate
        if facts.incident_type == "theft" or estimate is not None:
            calculation = calculate_payable(
                CalculationInput(
                    incident_type=facts.incident_type,
                    incident_date=facts.incident_date,
                    vehicle_year=policy.vehicle_year,
                    idv=policy.idv,
                    compulsory_deductible=policy.compulsory_deductible,
                    voluntary_deductible=policy.voluntary_deductible,
                    zero_depreciation_add_on=policy.zero_depreciation_add_on,
                    zero_depreciation_claims_used=policy.zero_depreciation_claims_used,
                    depreciation_rates=policy.depreciation_rates,
                    parts=estimate.parts if estimate else (),
                    labour_cost=estimate.labour_cost if estimate else Decimal("0"),
                    salvage_value=estimate.salvage_value if estimate else Decimal("0"),
                )
            )
        record_event(
            database_session,
            claim_id,
            "calculation_completed" if calculation else "calculation_skipped",
            {"payable_amount": str(calculation.payable_amount)} if calculation else {},
        )
        move("calculated")
        return {"calculation": calculation}

    def flags_step(state):
        flags = evaluate_flags(
            state["facts"],
            policy.terms.start_date,
            policy.terms.end_date,
            policy.idv,
            list(policy.existing_claims),
        )
        return {"flags": flags}

    def report_step(state):
        sources = build_sources(
            state["details"],
            state["verification"],
            state["flags"],
            state["calculation"],
            state["policy_result"],
            load_exclusion_numbers(database_session, policy.terms.policy_id),
        )
        if state["calculation"] is None:
            sources.append(
                ReportSource(
                    "N1", "Payable amount not calculated: no itemised repair estimate.", True
                )
            )
        elif estimate_is_provisional:
            sources.append(
                ReportSource(
                    "N2",
                    "Payable amount is provisional: it uses the garage estimate, "
                    "which an adjuster has not yet accessed.",
                    True,
                )
            )   
        report_result = create_report(database_session, llm_client, claim_id, sources)
        move("reported")
        move("under_review")
        return {"report_result": report_result, "outcome": "under_review"}

    graph = StateGraph(PipelineState)
    graph.add_node("verify_step", verify_step)
    graph.add_node("policy_step", policy_step)
    graph.add_node("calculation_step", calculation_step)
    graph.add_node("flags_step", flags_step)
    graph.add_node("report_step", report_step)

    graph.add_edge(START, "verify_step")
    graph.add_conditional_edges(
        "verify_step",
        lambda state: state["outcome"],
        {"verified": "policy_step", "needs_information": END},
    )
    graph.add_edge("policy_step", "calculation_step")
    graph.add_edge("calculation_step", "flags_step")
    graph.add_edge("flags_step", "report_step")
    graph.add_edge("report_step", END)

    return graph.compile().invoke({})