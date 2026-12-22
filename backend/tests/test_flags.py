from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from app.tools.flags import evaluate_flags
from app.tools.verification import ClaimFacts, ExistingClaim

POLICY_START = date(2026, 3, 1)
POLICY_END = date(2027, 2, 28)
IDV = Decimal("600000.00")

NORMAL_CLAIM = ClaimFacts(
    incident_date=date(2026, 8, 10),
    reported_date=date(2026, 8, 12),
    claimed_amount=Decimal("40000.00"),
)


def flag_codes(claim, existing_claims=None) -> set[str]:
    flags = evaluate_flags(claim, POLICY_START, POLICY_END, IDV, existing_claims or [])
    return {flag.code for flag in flags}


def test_normal_claim_has_no_flags():
    assert flag_codes(NORMAL_CLAIM) == set()


def test_incident_just_after_policy_start_is_flagged():
    early_claim = replace(NORMAL_CLAIM, incident_date=date(2026, 3, 4), reported_date=date(2026, 3, 5))
    assert "incident_near_policy_start" in flag_codes(early_claim)


def test_incident_just_before_policy_end_is_flagged():
    late_claim = replace(NORMAL_CLAIM, incident_date=date(2027, 2, 25), reported_date=date(2027, 2, 26))
    assert "incident_near_policy_end" in flag_codes(late_claim)


def test_two_recent_claims_are_flagged_but_one_is_not():
    incident_date = NORMAL_CLAIM.incident_date
    recent_claims = [
        ExistingClaim(incident_date - timedelta(days=100), "accident"),
        ExistingClaim(incident_date - timedelta(days=200), "fire"),
    ]
    assert "repeat_claims" in flag_codes(NORMAL_CLAIM, recent_claims)
    assert "repeat_claims" not in flag_codes(NORMAL_CLAIM, recent_claims[:1])


def test_old_claims_are_not_counted():
    old_claims = [
        ExistingClaim(NORMAL_CLAIM.incident_date - timedelta(days=400), "accident"),
        ExistingClaim(NORMAL_CLAIM.incident_date - timedelta(days=500), "accident"),
    ]
    assert "repeat_claims" not in flag_codes(NORMAL_CLAIM, old_claims)


def test_amount_flag_triggers_strictly_above_half_of_idv():
    at_limit = replace(NORMAL_CLAIM, claimed_amount=Decimal("300000.00"))
    above_limit = replace(NORMAL_CLAIM, claimed_amount=Decimal("300000.01"))
    assert "high_amount_vs_idv" not in flag_codes(at_limit)
    assert "high_amount_vs_idv" in flag_codes(above_limit)


def test_report_before_incident_is_flagged():
    impossible_claim = replace(NORMAL_CLAIM, reported_date=date(2026, 8, 9))
    assert "reported_before_incident" in flag_codes(impossible_claim)


def test_every_flag_shows_reason_and_rule():
    risky_claim = replace(
        NORMAL_CLAIM, incident_date=date(2026, 3, 4), claimed_amount=Decimal("350000.00")
    )
    flags = evaluate_flags(risky_claim, POLICY_START, POLICY_END, IDV, [])
    assert flags and all(flag.reason and flag.rule for flag in flags)