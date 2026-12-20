from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

TOTAL_LOSS_THRESHOLD = Decimal("0.75")
MAX_ZERO_DEPRECIATION_CLAIMS = 2
VALID_PART_TYPES = {"metal", "fibre_plastic", "glass", "rubber_battery_tyre"}


@dataclass(frozen=True)
class PartLine:
    description: str
    part_type: str
    cost: Decimal


@dataclass(frozen=True)
class CalculationInput:
    incident_type: str
    incident_date: date
    vehicle_year: int
    idv: Decimal
    compulsory_deductible: Decimal
    voluntary_deductible: Decimal
    zero_depreciation_add_on: bool
    zero_depreciation_claims_used: int
    depreciation_rates: dict
    parts: tuple[PartLine, ...]
    labour_cost: Decimal
    salvage_value: Decimal = Decimal("0.00")


@dataclass(frozen=True)
class CalculationStep:
    label: str
    amount: Decimal
    rule: str
    clause_reference: str | None = None


@dataclass(frozen=True)
class CalculationResult:
    payable_amount: Decimal
    is_total_loss: bool
    steps: tuple[CalculationStep, ...]


def to_money(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def depreciation_percent(
    part_type: str, vehicle_age_years: int, depreciation_rates: dict
) -> Decimal:
    if part_type not in VALID_PART_TYPES:
        raise ValueError(f"unknown part type: {part_type}")

    if part_type == "metal":
        age_brackets = sorted(
            depreciation_rates["metal_by_age_years"].items(),
            key=lambda bracket: Decimal(bracket[0]),
        )
        for upper_age_bound, percent in age_brackets:
            if Decimal(vehicle_age_years) <= Decimal(upper_age_bound):
                return Decimal(str(percent))
        return Decimal(str(depreciation_rates["metal_older_than_five_years"]))

    return Decimal(str(depreciation_rates[part_type]))


def calculate_payable(calculation_input: CalculationInput) -> CalculationResult:
    steps: list[CalculationStep] = []

    total_deductible = (
        calculation_input.compulsory_deductible + calculation_input.voluntary_deductible
    )
    gross_parts_cost = sum((part.cost for part in calculation_input.parts), Decimal("0"))
    gross_repair_cost = gross_parts_cost + calculation_input.labour_cost

    is_total_loss = (
        calculation_input.incident_type == "theft"
        or gross_repair_cost > calculation_input.idv * TOTAL_LOSS_THRESHOLD
    )

    if is_total_loss:
        salvage_to_deduct = (
            Decimal("0")
            if calculation_input.incident_type == "theft"
            else calculation_input.salvage_value
        )
        settlement_rule = (
        "Theft is settled at IDV; no salvage applies to a stolen vehicle"
        if calculation_input.incident_type == "theft"
        else "Repair cost above 75% of IDV is settled at IDV less salvage"
        )
        settlement_amount = calculation_input.idv - salvage_to_deduct
        steps.append(
            CalculationStep(
                "Total-loss settlement",
                to_money(settlement_amount),
                settlement_rule,
                "1.2",
            )
        )
        after_deductibles = settlement_amount - total_deductible
        steps.append(
            CalculationStep(
                "After deductibles",
                to_money(after_deductibles),
                "Compulsory plus voluntary deductible subtracted",
                "3.1",
            )
        )
        payable_amount = to_money(max(Decimal("0"), after_deductibles))
        steps.append(
            CalculationStep("Payable amount", payable_amount, "Floored at zero")
        )
        return CalculationResult(payable_amount, True, tuple(steps))

    zero_depreciation_applies = (
        calculation_input.zero_depreciation_add_on
        and calculation_input.zero_depreciation_claims_used < MAX_ZERO_DEPRECIATION_CLAIMS
    )
    vehicle_age_years = max(
        0, calculation_input.incident_date.year - calculation_input.vehicle_year
    )

    total_depreciation = Decimal("0")
    for part in calculation_input.parts:
        if zero_depreciation_applies:
            percent = Decimal("0")
        else:
            percent = depreciation_percent(
                part.part_type, vehicle_age_years, calculation_input.depreciation_rates
            )
        depreciation_amount = to_money(part.cost * percent / Decimal("100"))
        total_depreciation += depreciation_amount
        steps.append(
            CalculationStep(
                f"Depreciation on {part.description}",
                depreciation_amount,
                f"{part.part_type} at {percent}%"
                + (" (zero-depreciation add-on)" if zero_depreciation_applies else ""),
                "3.2",
            )
        )

    parts_after_depreciation = gross_parts_cost - total_depreciation
    steps.append(
        CalculationStep(
            "Parts after depreciation",
            to_money(parts_after_depreciation),
            "Gross parts cost minus depreciation",
        )
    )
    steps.append(
        CalculationStep(
            "Labour", to_money(calculation_input.labour_cost), "Labour is not depreciated"
        )
    )

    subtotal = parts_after_depreciation + calculation_input.labour_cost
    steps.append(
        CalculationStep("Subtotal", to_money(subtotal), "Parts after depreciation plus labour")
    )

    after_deductibles = subtotal - total_deductible
    steps.append(
        CalculationStep(
            "After deductibles",
            to_money(after_deductibles),
            "Compulsory plus voluntary deductible subtracted",
            "3.1",
        )
    )

    capped_amount = min(after_deductibles, calculation_input.idv)
    payable_amount = to_money(max(Decimal("0"), capped_amount))
    steps.append(
        CalculationStep(
            "Payable amount", payable_amount, "Capped at IDV and floored at zero", "1.2"
        )
    )
    return CalculationResult(payable_amount, False, tuple(steps))