import json
import os
from datetime import date

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DEPRECIATION_RATES = {
    # key = upper bound of vehicle age in years, value = percent
    "metal_by_age_years": {"0.5": 5, "1": 15, "2": 20, "3": 30, "4": 40, "5": 50},
    "metal_older_than_five_years": 50,
    "fibre_plastic": 30,
    "glass": 0,
    "rubber_battery_tyre": 50,
}

SYNTHETIC_POLICIES = [
    {
        "id": "MOT-2026-0001",
        "holder_name": "Rahul Verma",
        "vehicle_registration": "DL-01-AB-1234",
        "vehicle_make": "Maruti",
        "vehicle_model": "Swift VXi",
        "vehicle_year": 2022,
        "start_date": date(2026, 3, 1),
        "end_date": date(2027, 2, 28),
        "idv": "600000.00",
        "compulsory_deductible": "1000.00",
        "voluntary_deductible": "2500.00",
        "zero_depreciation": True,
        "engine_protect": False,
        "roadside_assistance": True,
        "ncb_percent": 20,
        "reporting_limit_days": 7,
        "police_report_threshold": "50000.00",
    },
    {
        "id": "MOT-2026-0002",
        "holder_name": "Priya Nair",
        "vehicle_registration": "MH-12-CD-5678",
        "vehicle_make": "Hyundai",
        "vehicle_model": "Creta SX",
        "vehicle_year": 2020,
        "start_date": date(2026, 1, 1),
        "end_date": date(2026, 12, 31),
        "idv": "900000.00",
        "compulsory_deductible": "1000.00",
        "voluntary_deductible": "0.00",
        "zero_depreciation": False,
        "engine_protect": True,
        "roadside_assistance": False,
        "ncb_percent": 35,
        "reporting_limit_days": 7,
        "police_report_threshold": "50000.00",
    },
    {
        # Deliberately expired, used to test the "policy not active" check
        "id": "MOT-2026-0003",
        "holder_name": "Arjun Mehta",
        "vehicle_registration": "KA-03-EF-9012",
        "vehicle_make": "Honda",
        "vehicle_model": "City ZX",
        "vehicle_year": 2018,
        "start_date": date(2025, 6, 15),
        "end_date": date(2026, 6, 14),
        "idv": "350000.00",
        "compulsory_deductible": "1000.00",
        "voluntary_deductible": "5000.00",
        "zero_depreciation": False,
        "engine_protect": False,
        "roadside_assistance": False,
        "ncb_percent": 0,
        "reporting_limit_days": 7,
        "police_report_threshold": "50000.00",
    },
]

INSERT_POLICY = text(
    """
    INSERT INTO policies (
        id, holder_name, vehicle_registration, vehicle_make, vehicle_model,
        vehicle_year, start_date, end_date, idv, compulsory_deductible,
        voluntary_deductible, zero_depreciation, engine_protect,
        roadside_assistance, ncb_percent, reporting_limit_days,
        police_report_threshold, depreciation_rates
    ) VALUES (
        :id, :holder_name, :vehicle_registration, :vehicle_make, :vehicle_model,
        :vehicle_year, :start_date, :end_date, :idv, :compulsory_deductible,
        :voluntary_deductible, :zero_depreciation, :engine_protect,
        :roadside_assistance, :ncb_percent, :reporting_limit_days,
        :police_report_threshold, CAST(:depreciation_rates AS jsonb)
    )
    ON CONFLICT (id) DO NOTHING
    """
)


def seed_policies() -> None:
    database_url = os.environ["DATABASE_URL"].replace(
        "postgresql://", "postgresql+psycopg://"
    )
    seed_engine = create_engine(database_url)
    inserted_count = 0

    with seed_engine.begin() as connection:
        for policy in SYNTHETIC_POLICIES:
            insert_result = connection.execute(
                INSERT_POLICY,
                {**policy, "depreciation_rates": json.dumps(DEPRECIATION_RATES)},
            )
            inserted_count += insert_result.rowcount

    print(
        f"Inserted {inserted_count} new policies, "
        f"skipped {len(SYNTHETIC_POLICIES) - inserted_count} that already existed."
    )


if __name__ == "__main__":
    seed_policies()