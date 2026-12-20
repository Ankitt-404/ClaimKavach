import random
from datetime import date
from decimal import Decimal

from app.tools.calculation import CalculationInput, PartLine

DEPRECIATION_RATES = {
    "metal_by_age_years": {"0.5": 5, "1": 15, "2": 20, "3": 30, "4": 40, "5": 50},
    "metal_older_than_five_years": 50,
    "fibre_plastic": 30,
    "glass": 0,
    "rubber_battery_tyre": 50,
}

PART_TYPES = ["metal", "fibre_plastic", "glass", "rubber_battery_tyre"]
INCIDENT_TYPES = ["accident", "fire", "natural_calamity", "theft"]


def paise_to_money(paise: int) -> Decimal:
    return Decimal(paise) / Decimal(100)


def generate_one_input(random_source: random.Random) -> CalculationInput:
    idv_rupees = random_source.randrange(100_000, 1_500_001, 1000)
    incident_type = random_source.choice(INCIDENT_TYPES)

    parts_count = random_source.randint(0, 8)
    parts = [
        PartLine(
            f"part-{index}",
            random_source.choice(PART_TYPES),
            paise_to_money(random_source.randint(1000, 15_000_000)),
        )
        for index in range(parts_count)
    ]
    labour_paise = random_source.randint(0, 8_000_000)

    # Boundary cases: repair cost exactly at, just below, and just above 75% of IDV
    if incident_type != "theft" and random_source.random() < 0.10:
        boundary_paise = idv_rupees * 75
        labour_paise = random_source.randint(0, boundary_paise // 2)
        offset_paise = random_source.choice([-1, 0, 1])
        parts = [
            PartLine(
                "boundary-part",
                random_source.choice(PART_TYPES),
                paise_to_money(boundary_paise - labour_paise + offset_paise),
            )
        ]

    return CalculationInput(
        incident_type=incident_type,
        incident_date=date(2026, random_source.randint(1, 12), random_source.randint(1, 28)),
        vehicle_year=random_source.randint(2008, 2026),
        idv=Decimal(idv_rupees),
        compulsory_deductible=Decimal(random_source.choice([1000, 2000])),
        voluntary_deductible=Decimal(random_source.choice([0, 500, 2500, 5000, 15000])),
        zero_depreciation_add_on=random_source.choice([True, False]),
        zero_depreciation_claims_used=random_source.randint(0, 3),
        depreciation_rates=DEPRECIATION_RATES,
        parts=tuple(parts),
        labour_cost=paise_to_money(labour_paise),
        salvage_value=paise_to_money(random_source.randint(0, idv_rupees * 100 // 5)),
    )


def generate_claim_inputs(count: int, seed: int) -> list[CalculationInput]:
    random_source = random.Random(seed)
    return [generate_one_input(random_source) for _ in range(count)]