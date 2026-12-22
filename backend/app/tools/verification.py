import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

COVERED_INCIDENT_TYPES = {"accident", "theft", "fire", "natural_calamity"}
POLICE_REPORT_ALWAYS_REQUIRED = {"theft", "fire"}

REQUIRED_CLAIM_FIELDS = (
    "policy_id",
    "vehicle_registration",
    "incident_date",
    "reported_date",
    "incident_type",
    "location",
    "claimed_amount",
    "driver_licence_valid",
    "third_party_injury"
)


@dataclass(frozen=True)
class PolicyTerms:
    policy_id: str
    vehicle_registration: str
    start_date: date
    end_date: date
    reporting_limit_days: int
    police_report_threshold: Decimal


@dataclass(frozen=True)
class ClaimFacts:
    policy_id: str | None = None
    vehicle_registration: str | None = None
    incident_date: date | None = None
    reported_date: date | None = None
    incident_type: str | None = None
    location: str | None = None
    claimed_amount: Decimal | None = None
    driver_licence_valid: bool | None = None
    police_report_number: str | None = None
    third_party_injury: bool | None = None


@dataclass(frozen=True)
class ExistingClaim:
    incident_date: date
    incident_type: str


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    reason: str
    kind: str  # "missing_information" or "eligibility"
    clause_reference: str | None = None


@dataclass(frozen=True)
class VerificationReport:
    checks: tuple[CheckResult, ...]

    @property
    def all_passed(self) -> bool:
        return all(check.passed for check in self.checks)

    @property
    def failed_checks(self) -> tuple[CheckResult, ...]:
        return tuple(check for check in self.checks if not check.passed)


def normalize_registration(registration: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", registration).upper()


def check_required_fields(claim: ClaimFacts) -> CheckResult:
    missing_fields = [
        field_name
        for field_name in REQUIRED_CLAIM_FIELDS
        if getattr(claim, field_name) in (None, "")
    ]
    if missing_fields:
        return CheckResult(
            "required_fields_complete",
            False,
            f"missing: {', '.join(missing_fields)}",
            "missing_information",
            "4.2",
        )
    return CheckResult(
        "required_fields_complete", True, "all required fields present",
        "missing_information", "4.2",
    )


def check_policy_active(policy: PolicyTerms, claim: ClaimFacts) -> CheckResult:
    is_active = policy.start_date <= claim.incident_date <= policy.end_date
    reason = (
        "incident date is inside the policy period"
        if is_active
        else f"incident {claim.incident_date} is outside "
        f"{policy.start_date} to {policy.end_date}"
    )
    return CheckResult("policy_active_on_incident_date", is_active, reason, "eligibility")


def check_registration_matches(policy: PolicyTerms, claim: ClaimFacts) -> CheckResult:
    matches = normalize_registration(policy.vehicle_registration) == normalize_registration(
        claim.vehicle_registration
    )
    reason = (
        "registration matches the policy"
        if matches
        else "registration does not match the insured vehicle"
    )
    return CheckResult("registration_matches_policy", matches, reason, "eligibility")


def check_incident_type_covered(claim: ClaimFacts) -> CheckResult:
    is_covered = claim.incident_type in COVERED_INCIDENT_TYPES
    reason = (
        f"{claim.incident_type} is a covered incident type"
        if is_covered
        else f"{claim.incident_type} is not a covered incident type"
    )
    return CheckResult("incident_type_covered", is_covered, reason, "eligibility", "1.1")


def check_driver_licence(claim: ClaimFacts) -> CheckResult:
    is_valid = claim.driver_licence_valid is True
    reason = (
        "driver held a valid licence"
        if is_valid
        else "driver did not hold a valid licence (exclusion)"
    )
    return CheckResult("driver_licence_valid", is_valid, reason, "eligibility", "2.1")

def police_report_required(
    incident_type: str | None,
    third_party_injury: bool,
    claimed_amount: Decimal,
    police_report_threshold: Decimal,
) -> bool:
    return (
        incident_type in POLICE_REPORT_ALWAYS_REQUIRED
        or third_party_injury
        or claimed_amount > police_report_threshold
    )


def check_police_report(policy: PolicyTerms, claim: ClaimFacts) -> CheckResult:
        report_required = police_report_required(
        claim.incident_type,
        claim.third_party_injury,
        claim.claimed_amount,
        policy.police_report_threshold,
    )
        has_report = bool(claim.police_report_number)
        if report_required and not has_report:
            return CheckResult(
            "police_report_present", False,
            "a police report is required for this claim but none was given",
            "missing_information", "4.3",
        )
        reason = "police report provided" if report_required else "no police report required"
        return CheckResult("police_report_present", True, reason, "missing_information", "4.2")



def check_reported_in_time(policy: PolicyTerms, claim: ClaimFacts) -> CheckResult:
    days_taken_to_report = (claim.reported_date - claim.incident_date).days
    if days_taken_to_report < 0:
        return CheckResult(
            "reported_within_limit", False,
            "report date is before the incident date", "eligibility", "4.1",
        )
    is_in_time = days_taken_to_report <= policy.reporting_limit_days
    reason = (
        f"reported after {days_taken_to_report} days "
        f"(limit {policy.reporting_limit_days})"
    )
    return CheckResult("reported_within_limit", is_in_time, reason, "eligibility", "4.1")


def check_not_duplicate(
    claim: ClaimFacts, existing_claims: list[ExistingClaim]
) -> CheckResult:
    is_duplicate = any(
        existing.incident_date == claim.incident_date
        and existing.incident_type == claim.incident_type
        for existing in existing_claims
    )
    reason = (
        "a claim for the same incident already exists"
        if is_duplicate
        else "no duplicate claim found"
    )
    return CheckResult("not_duplicate_claim", not is_duplicate, reason, "eligibility")


def verify_claim(
    policy: PolicyTerms,
    claim: ClaimFacts,
    existing_claims: list[ExistingClaim],
) -> VerificationReport:
    completeness_result = check_required_fields(claim)
    if not completeness_result.passed:
        # The remaining checks need these fields, so stop here
        return VerificationReport((completeness_result,))

    return VerificationReport(
        (
            completeness_result,
            check_policy_active(policy, claim),
            check_registration_matches(policy, claim),
            check_incident_type_covered(claim),
            check_driver_licence(claim),
            check_police_report(policy, claim),
            check_reported_in_time(policy, claim),
            check_not_duplicate(claim, existing_claims),
        )
    )