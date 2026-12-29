from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.api.estimate_schemas import MAX_PARTS, EstimateInput

GOOD_PART = {"description": "front bumper", "part_type": "fibre_plastic", "cost": "25000.00"}


def test_valid_estimate_becomes_part_lines():
    estimate_input = EstimateInput(parts=[GOOD_PART], labour_cost="15000.00")
    part_lines = estimate_input.to_part_lines()
    assert part_lines[0].cost == Decimal("25000.00")
    assert estimate_input.salvage_value == Decimal("0")


@pytest.mark.parametrize(
    "bad_part",
    [
        {**GOOD_PART, "part_type": "unobtainium"},
        {**GOOD_PART, "cost": "0"},
        {**GOOD_PART, "cost": "-5.00"},
        {**GOOD_PART, "cost": "10.123"},
        {**GOOD_PART, "description": ""},
        {**GOOD_PART, "extra_field": "x"},
    ],
)
def test_bad_parts_are_rejected(bad_part):
    with pytest.raises(ValidationError):
        EstimateInput(parts=[bad_part], labour_cost="0")


def test_estimate_needs_between_one_and_the_maximum_number_of_parts():
    with pytest.raises(ValidationError):
        EstimateInput(parts=[], labour_cost="0")
    with pytest.raises(ValidationError):
        EstimateInput(parts=[GOOD_PART] * (MAX_PARTS + 1), labour_cost="0")


def test_negative_labour_or_salvage_is_rejected():
    with pytest.raises(ValidationError):
        EstimateInput(parts=[GOOD_PART], labour_cost="-1")
    with pytest.raises(ValidationError):
        EstimateInput(parts=[GOOD_PART], labour_cost="0", salvage_value="-1")