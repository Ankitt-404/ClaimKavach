import pytest

from app.agents import policy_check
from app.llm.client import LlmUnavailableError
from types import SimpleNamespace
CLAUSES = {"2.3": "Cover applies only within India and nowhere else."}

def test_wiring_skips_unconfident_supporting_clauses(recorded_events, monkeypatch):
    exclusion = SimpleNamespace(clause_number="2.3", clause_text=CLAUSES["2.3"])
    supporting = SimpleNamespace(clause_number="1.1", clause_text="Supporting clause text.")
    search_result = SimpleNamespace(
        exclusion_clauses=(exclusion,),
        supporting_clauses=(supporting,),
        is_confident=False,
    )
    monkeypatch.setattr(policy_check, "find_clauses", lambda *args: search_result)

    finding = policy_check.PolicyFinding(
        clause_number="1.1", quote="Supporting clause text.",
        kind="coverage", explanation="test",
    )
    fake_client = SimpleNamespace(
        complete_structured=lambda *args: policy_check.PolicyCheckResponse(
            findings=[finding]
        )
    )

    result = policy_check.check_claim_against_policy(
        None, fake_client, "claim-1", "MOT-2026-0001", {}, ["I hit a divider"]
    )
    assert result.rejected_findings[0]["rejection_reason"] == "clause_not_retrieved"



@pytest.fixture
def recorded_events(monkeypatch):
    events = []
    monkeypatch.setattr(policy_check, "record_event", lambda *args: events.append(args))
    return events


def run_with_finding(clause_number, quote):
    finding = policy_check.PolicyFinding(
        clause_number=clause_number, quote=quote, kind="exclusion", explanation="test"
    )
    response = policy_check.PolicyCheckResponse(findings=[finding])
    return policy_check.run_policy_check(
        None, "claim-1", {}, [], CLAUSES, lambda messages: response
    )


def test_valid_quote_is_accepted(recorded_events):
    result = run_with_finding("2.3", "Cover applies only within India")
    assert len(result.accepted_findings) == 1
    assert not result.needs_human
    assert recorded_events[0][2] == "policy_check"


@pytest.mark.parametrize(
    "clause_number, quote, expected_reason",
    [
        ("2.3", "Cover applies everywhere in Asia", "quote_not_found"),
        ("9.9", "Cover applies only within India", "clause_not_retrieved"),
        ("2.3", "India", "quote_too_short"),
    ],
)
def test_bad_finding_is_rejected(recorded_events, clause_number, quote, expected_reason):
    result = run_with_finding(clause_number, quote)
    assert result.rejected_findings[0]["rejection_reason"] == expected_reason
    assert result.needs_human


def test_model_outage_needs_human(recorded_events):
    def unavailable_model(messages):
        raise LlmUnavailableError("down")

    result = policy_check.run_policy_check(
        None, "claim-1", {}, [], CLAUSES, unavailable_model
    )
    assert result.needs_human
    assert result.failure_reason == "LlmUnavailableError"