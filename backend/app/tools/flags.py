from dataclasses import dataclass
from decimal import Decimal

from app.tools.verification import ClaimFacts, ExistingClaim

NEAR_POLICY_EDGE_DAYS = 7
REPEAT_CLAIM_WINDOW_DAYS = 365
REPEAT_CLAIM_COUNT = 2
HIGH_AMOUNT_SHARE_OF_IDV = Decimal("0.50")


@dataclass(frozen=True)
class Flag:
    code: str
    reason: str
    rule: str


def evaluate_flags(
    claim: ClaimFacts,
    policy_start_date,
    policy_end_date,
    idv: Decimal,
    existing_claims: list[ExistingClaim],
) -> tuple[Flag, ...]:
    flags: list[Flag] = []

    if claim.incident_date is not None:
        days_after_start = (claim.incident_date - policy_start_date).days
        if 0 <= days_after_start <= NEAR_POLICY_EDGE_DAYS:
            flags.append(
                Flag(
                    "incident_near_policy_start",
                    f"Incident happened {days_after_start} days after the policy started",
                    f"Incident within {NEAR_POLICY_EDGE_DAYS} days of the policy start",
                )
            )

        days_before_end = (policy_end_date - claim.incident_date).days
        if 0 <= days_before_end <= NEAR_POLICY_EDGE_DAYS:
            flags.append(
                Flag(
                    "incident_near_policy_end",
                    f"Incident happened {days_before_end} days before the policy ended",
                    f"Incident within {NEAR_POLICY_EDGE_DAYS} days of the policy end",
                )
            )

        recent_claim_count = sum(
            1
            for earlier_claim in existing_claims
            if 0 < (claim.incident_date - earlier_claim.incident_date).days <= REPEAT_CLAIM_WINDOW_DAYS
        )
        if recent_claim_count >= REPEAT_CLAIM_COUNT:
            flags.append(
                Flag(
                    "repeat_claims",
                    f"{recent_claim_count} earlier claims in the {REPEAT_CLAIM_WINDOW_DAYS} days before this incident",
                    f"{REPEAT_CLAIM_COUNT} or more claims within {REPEAT_CLAIM_WINDOW_DAYS} days",
                )
            )

    if claim.claimed_amount is not None and claim.claimed_amount > idv * HIGH_AMOUNT_SHARE_OF_IDV:
        share_percent = (claim.claimed_amount / idv * 100).quantize(Decimal("1"))
        flags.append(
            Flag(
                "high_amount_vs_idv",
                f"Claimed amount {claim.claimed_amount} is {share_percent}% of the IDV {idv}",
                f"Claimed amount above {HIGH_AMOUNT_SHARE_OF_IDV * 100:.0f}% of IDV",
            )
        )

    if (
        claim.incident_date is not None
        and claim.reported_date is not None
        and claim.reported_date < claim.incident_date
    ):
        flags.append(
            Flag(
                "reported_before_incident",
                f"Report date {claim.reported_date} is before the incident date {claim.incident_date}",
                "Report date earlier than incident date",
            )
        )

    return tuple(flags)