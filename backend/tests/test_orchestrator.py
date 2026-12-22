from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents import orchestrator
from app.claim_details import CurrentDetail
from app.state_machine import ALLOWED_TRANSITIONS
from app.tools.verification import PolicyTerms

POLICY = orchestrator.PolicyContext(
    terms=PolicyTerms(
        "MOT-2026-0001", "DL-01-AB-1234", date(2026, 3, 1), date(2027, 2, 28),
        7, Decimal("50000"),
    ),
    idv=Decimal("600000"),
    vehicle_year=2022,
    compulsory_deductible=Decimal("1000"),
    voluntary_deductible=Decimal("2500"),
    zero_depreciation_add_on=True,
    zero_depreciation_claims_used=0,
    depreciation_rates={},
)

VALUES = {
    "policy_id": "MOT-2026-0001",
    "vehicle_registration": "DL-01-AB-1234",
    "incident_date": "2026-12-21",
    "reported_date": "2026-12-22",
    "incident_type": "accident",
    "location": "Delhi",
    "claimed_amount": "40000",
    "driver_licence_valid": "true",
    "third_party_injury": "false",
}


@pytest.fixture
def run_pipeline(monkeypatch):
    def run(values):
        states = ["collecting"]

        def fake_transition(session, claim_id, new_state, role, user):
            assert new_state in ALLOWED_TRANSITIONS[states[-1]]
            states.append(new_state)

        details = {
            name: CurrentDetail(value, "system", "test") for name, value in values.items()
        }
        monkeypatch.setattr(orchestrator, "transition_claim", fake_transition)
        monkeypatch.setattr(orchestrator, "load_current_details", lambda *args: details)
        monkeypatch.setattr(orchestrator, "record_event", lambda *args: None)
        monkeypatch.setattr(orchestrator, "load_exclusion_numbers", lambda *args: frozenset())
        monkeypatch.setattr(
            orchestrator,
            "check_claim_against_policy",
            lambda *args: SimpleNamespace(accepted_findings=[], needs_human=False),
        )
        monkeypatch.setattr(orchestrator, "create_report", lambda *args: args[3])
        return orchestrator.run_claim_pipeline(None, None, "claim-1", POLICY, []), states

    return run


def test_missing_information_returns_to_collecting(run_pipeline):
    values = {name: value for name, value in VALUES.items() if name != "location"}
    result, states = run_pipeline(values)
    assert result["outcome"] == "needs_information"
    assert states[-1] == "collecting"


def test_accident_without_estimate_is_not_calculated(run_pipeline):
    result, states = run_pipeline(VALUES)
    assert result["calculation"] is None
    assert states[-1] == "under_review"


def test_theft_is_calculated_without_estimate(run_pipeline):
    theft_values = {**VALUES, "incident_type": "theft", "police_report_number": "FIR-1"}
    result, states = run_pipeline(theft_values)
    assert result["calculation"].payable_amount == Decimal("596500.00")
    assert states[-1] == "under_review"