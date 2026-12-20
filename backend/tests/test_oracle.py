from decimal import Decimal

from app.tools.calculation import calculate_payable
from evals.generator import generate_claim_inputs
from evals.oracle import oracle_payable

CLAIM_COUNT = 5000
SEED = 20261220


def test_pipeline_matches_oracle_on_generated_claims():
    mismatches = []
    total_loss_count = 0

    for calculation_input in generate_claim_inputs(CLAIM_COUNT, SEED):
        pipeline_result = calculate_payable(calculation_input)
        oracle_paise, oracle_total_loss = oracle_payable(calculation_input)
        oracle_amount = Decimal(oracle_paise) / Decimal(100)
        total_loss_count += oracle_total_loss

        if (
            pipeline_result.payable_amount != oracle_amount
            or pipeline_result.is_total_loss != oracle_total_loss
        ):
            mismatches.append((calculation_input, pipeline_result.payable_amount, oracle_amount))

    # Make sure both paths were actually exercised
    assert 0 < total_loss_count < CLAIM_COUNT

    assert not mismatches, (
        f"{len(mismatches)} of {CLAIM_COUNT} claims disagree. First: "
        f"type={mismatches[0][0].incident_type}, "
        f"salvage={mismatches[0][0].salvage_value}, "
        f"pipeline={mismatches[0][1]}, oracle={mismatches[0][2]}"
    )