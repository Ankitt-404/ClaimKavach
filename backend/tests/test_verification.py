from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.tools.verification import (
    ClaimFacts,
    ExistingClaim,
    PolicyTerms,
    verify_claim,
)

POLICY = PolicyTerms(
    policy_id="MOT-2026-0001",
    vehicle_registration="DL-01-AB-1234",
    start_date=date(2026, 3, 1),
    end_date=date(2027, 2, 28),
    reporting_limit_days=7,
    police_report_threshold=Decimal("50000.00"),
)

VALID_CLAIM = ClaimFacts(
    policy_id="MOT-2026-0001",
    vehicle_registration="DL-01-AB-1234",
    incident_date=date(2026, 8, 10),
    reported_date=date(2026, 8, 12),
    incident_type="accident",
    location="Delhi",
    claimed_amount=Decimal("40000.00"),
    driver_licence_valid=True,
    third_party_injury=False,
)


def failed_check_names(claim: ClaimFacts, existing_claims=None) -> set[str]:
    verification_report = verify_claim(POLICY, claim, existing_claims or [])
    return {check.name for check in verification_report.failed_checks}


def test_valid_claim_passes_everything():
    assert verify_claim(POLICY, VALID_CLAIM, []).all_passed


def test_incident_after_policy_end_fails():
    late_claim = replace(
        VALID_CLAIM, incident_date=date(2027, 3, 5), reported_date=date(2027, 3, 6)
    )
    assert "policy_active_on_incident_date" in failed_check_names(late_claim)


def test_incident_before_policy_start_fails():
    early_claim = replace(
        VALID_CLAIM, incident_date=date(2026, 2, 20), reported_date=date(2026, 2, 21)
    )
    assert "policy_active_on_incident_date" in failed_check_names(early_claim)


def test_registration_mismatch_fails():
    other_vehicle = replace(VALID_CLAIM, vehicle_registration="MH-12-ZZ-0001")
    assert "registration_matches_policy" in failed_check_names(other_vehicle)


def test_registration_format_differences_still_match():
    spaced_registration = replace(VALID_CLAIM, vehicle_registration="dl 01 ab 1234")
    assert verify_claim(POLICY, spaced_registration, []).all_passed


def test_unsupported_incident_type_fails():
    unsupported_claim = replace(VALID_CLAIM, incident_type="wear_and_tear")
    assert "incident_type_covered" in failed_check_names(unsupported_claim)


def test_invalid_licence_fails():
    unlicensed_claim = replace(VALID_CLAIM, driver_licence_valid=False)
    assert "driver_licence_valid" in failed_check_names(unlicensed_claim)


def test_theft_without_police_report_fails():
    theft_claim = replace(VALID_CLAIM, incident_type="theft")
    assert "police_report_present" in failed_check_names(theft_claim)


def test_theft_with_police_report_passes():
    theft_claim = replace(
        VALID_CLAIM, incident_type="theft", police_report_number="FIR-778"
    )
    assert verify_claim(POLICY, theft_claim, []).all_passed


def test_large_amount_without_police_report_fails():
    expensive_claim = replace(VALID_CLAIM, claimed_amount=Decimal("75000.00"))
    assert "police_report_present" in failed_check_names(expensive_claim)


def test_late_reporting_fails():
    late_report = replace(VALID_CLAIM, reported_date=date(2026, 8, 20))
    assert "reported_within_limit" in failed_check_names(late_report)


def test_report_on_last_allowed_day_passes():
    last_day_report = replace(VALID_CLAIM, reported_date=date(2026, 8, 17))
    assert verify_claim(POLICY, last_day_report, []).all_passed


def test_report_before_incident_fails():
    impossible_report = replace(VALID_CLAIM, reported_date=date(2026, 8, 9))
    assert "reported_within_limit" in failed_check_names(impossible_report)


def test_missing_fields_are_reported_as_missing_information():
    incomplete_claim = replace(VALID_CLAIM, location=None, incident_type=None)
    verification_report = verify_claim(POLICY, incomplete_claim, [])
    assert not verification_report.all_passed
    assert verification_report.failed_checks[0].kind == "missing_information"
    assert "location" in verification_report.failed_checks[0].reason


def test_duplicate_claim_fails():
    earlier_claim = ExistingClaim(date(2026, 8, 10), "accident")
    assert "not_duplicate_claim" in failed_check_names(VALID_CLAIM, [earlier_claim])