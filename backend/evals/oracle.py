from decimal import Decimal

from app.tools.calculation import CalculationInput

# Written independently of the engine's rate lookup (keyed by whole-year age)
METAL_PERCENT_BY_AGE = {0: 5, 1: 15, 2: 20, 3: 30, 4: 40, 5: 50}
METAL_PERCENT_OLDER = 50
OTHER_PERCENT = {"fibre_plastic": 30, "glass": 0, "rubber_battery_tyre": 50}


def to_paise(amount: Decimal) -> int:
    paise = amount * 100
    assert paise == paise.to_integral_value(), "amount has more than 2 decimals"
    return int(paise)


def oracle_payable(calculation_input: CalculationInput) -> tuple[int, bool]:
    """Returns (payable in paise, is_total_loss)."""
    idv_paise = to_paise(calculation_input.idv)
    deductible_paise = to_paise(calculation_input.compulsory_deductible) + to_paise(
        calculation_input.voluntary_deductible
    )
    labour_paise = to_paise(calculation_input.labour_cost)
    salvage_paise = to_paise(calculation_input.salvage_value)
    part_costs = [(part.part_type, to_paise(part.cost)) for part in calculation_input.parts]

    gross_paise = sum(cost for _, cost in part_costs) + labour_paise

    # Theft is settled at IDV less deductibles; no salvage exists for a stolen car
    if calculation_input.incident_type == "theft":
        return max(0, idv_paise - deductible_paise), True

    # Repair above 75% of IDV (strictly), compared as integers: gross * 4 > idv * 3
    if gross_paise * 4 > idv_paise * 3:
        return max(0, idv_paise - salvage_paise - deductible_paise), True

    zero_depreciation_applies = (
        calculation_input.zero_depreciation_add_on
        and calculation_input.zero_depreciation_claims_used < 2
    )
    vehicle_age = max(0, calculation_input.incident_date.year - calculation_input.vehicle_year)

    parts_after_depreciation = 0
    for part_type, cost_paise in part_costs:
        if zero_depreciation_applies:
            percent = 0
        elif part_type == "metal":
            percent = METAL_PERCENT_BY_AGE.get(vehicle_age, METAL_PERCENT_OLDER)
        else:
            percent = OTHER_PERCENT[part_type]
        depreciation_paise = (cost_paise * percent + 50) // 100  # round half up
        parts_after_depreciation += cost_paise - depreciation_paise

    after_deductibles = parts_after_depreciation + labour_paise - deductible_paise
    return max(0, min(after_deductibles, idv_paise)), False