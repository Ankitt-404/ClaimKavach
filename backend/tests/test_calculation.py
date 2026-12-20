from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.tools.calculation import CalculationInput, PartLine, calculate_payable

RATES = {
    "metal_by_age_years": {"0.5": 5, "1": 15, "2": 20, "3": 30, "4": 40, "5": 50},
    "metal_older_than_five_years": 50,
    "fibre_plastic": 30,
    "glass": 0,
    "rubber_battery_tyre": 50,
}

BASE_INPUT = CalculationInput(
    incident_type="accident",
    incident_date=date(2026, 8, 10),
    vehicle_year=2022,  # age 4 at the incident, so metal depreciates 40%
    idv=Decimal("600000.00"),
    compulsory_deductible=Decimal("1000.00"),
    voluntary_deductible=Decimal("2500.00"),
    zero_depreciation_add_on=True,
    zero_depreciation_claims_used=0,
    depreciation_rates=RATES,
    parts=(PartLine("bumper", "metal", Decimal("40000.00")),),
    labour_cost=Decimal("10000.00"),
)


def test_zero_depreciation_example_from_spec():
    calculation_result = calculate_payable(BASE_INPUT)
    assert calculation_result.payable_amount == Decimal("46500.00")
    assert not calculation_result.is_total_loss


def test_metal_part_depreciates_forty_percent_at_age_four():
    without_add_on = replace(BASE_INPUT, zero_depreciation_add_on=False)
    # parts 40000 - 16000 = 24000, plus labour 10000 = 34000, minus 3500
    assert calculate_payable(without_add_on).payable_amount == Decimal("30500.00")


def test_mixed_part_types_use_their_own_rates():
    mixed_parts = (
        PartLine("door", "metal", Decimal("10000.00")),  # 40% -> 4000
        PartLine("bumper cover", "fibre_plastic", Decimal("5000.00")),  # 30% -> 1500
        PartLine("windshield", "glass", Decimal("8000.00")),  # 0%
        PartLine("tyre", "rubber_battery_tyre", Decimal("2000.00")),  # 50% -> 1000
    )
    mixed_input = replace(
        BASE_INPUT,
        zero_depreciation_add_on=False,
        parts=mixed_parts,
        labour_cost=Decimal("4000.00"),
        voluntary_deductible=Decimal("0.00"),
    )
    # parts 25000 - 6500 = 18500, plus labour 4000 = 22500, minus 1000
    assert calculate_payable(mixed_input).payable_amount == Decimal("21500.00")


def test_zero_depreciation_stops_after_two_claims():
    third_claim = replace(BASE_INPUT, zero_depreciation_claims_used=2)
    assert calculate_payable(third_claim).payable_amount == Decimal("30500.00")


def test_repair_above_75_percent_of_idv_is_total_loss():
    total_loss_input = replace(
        BASE_INPUT,
        parts=(PartLine("body", "metal", Decimal("400000.00")),),
        labour_cost=Decimal("100000.00"),
        salvage_value=Decimal("50000.00"),
    )
    calculation_result = calculate_payable(total_loss_input)
    assert calculation_result.is_total_loss
    assert calculation_result.payable_amount == Decimal("546500.00")


def test_theft_is_settled_at_idv_less_deductibles():
    theft_input = replace(BASE_INPUT, incident_type="theft", parts=(), labour_cost=Decimal("0"))
    calculation_result = calculate_payable(theft_input)
    assert calculation_result.is_total_loss
    assert calculation_result.payable_amount == Decimal("596500.00")


def test_payable_never_goes_below_zero():
    tiny_claim = replace(
        BASE_INPUT,
        parts=(PartLine("mirror", "glass", Decimal("1000.00")),),
        labour_cost=Decimal("500.00"),
    )
    assert calculate_payable(tiny_claim).payable_amount == Decimal("0.00")


def test_unknown_part_type_is_rejected():
    bad_input = replace(
        BASE_INPUT,
        zero_depreciation_add_on=False,
        parts=(PartLine("mystery", "titanium", Decimal("100.00")),),
    )
    with pytest.raises(ValueError):
        calculate_payable(bad_input)


def test_every_step_has_a_rule_shown_to_the_adjuster():
    calculation_result = calculate_payable(BASE_INPUT)
    assert all(step.rule for step in calculation_result.steps)


def test_higher_deductible_never_raises_payout():
    previous_payout = None
    for voluntary_amount in ("0", "1000", "2500", "10000", "50000", "999999"):
        varied_input = replace(
            BASE_INPUT, voluntary_deductible=Decimal(voluntary_amount)
        )
        current_payout = calculate_payable(varied_input).payable_amount
        if previous_payout is not None:
            assert current_payout <= previous_payout
        previous_payout = current_payout


def test_zero_depreciation_never_pays_less_than_depreciated():
    with_add_on = calculate_payable(BASE_INPUT).payable_amount
    without_add_on = calculate_payable(
        replace(BASE_INPUT, zero_depreciation_add_on=False)
    ).payable_amount
    assert with_add_on >= without_add_on