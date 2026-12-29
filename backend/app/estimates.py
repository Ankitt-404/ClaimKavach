import json
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import text

from app.agents.orchestrator import RepairEstimate
from app.events import record_event
from app.tools.calculation import PartLine

GARAGE_ESTIMATE = "garage_estimate"
ADJUSTER_ASSESSMENT = "adjuster_assessment"


@dataclass(frozen=True)
class StoredEstimate:
    source: str
    estimate: RepairEstimate


def save_estimate(
    database_session, claim_id, source, created_by, parts, labour_cost, salvage_value
) -> None:
    """Appends a new version. The caller commits."""
    parts_json = json.dumps(
        [
            {"description": part.description, "part_type": part.part_type, "cost": str(part.cost)}
            for part in parts
        ]
    )
    database_session.execute(
        text(
            "INSERT INTO repair_estimates "
            "(claim_id, source, parts, labour_cost, salvage_value, created_by) "
            "VALUES (:claim_id, :source, CAST(:parts AS jsonb), :labour_cost, "
            ":salvage_value, :created_by)"
        ),
        {
            "claim_id": claim_id,
            "source": source,
            "parts": parts_json,
            "labour_cost": labour_cost,
            "salvage_value": salvage_value,
            "created_by": created_by,
        },
    )
    parts_total = sum((part.cost for part in parts), Decimal("0"))
    record_event(
        database_session,
        claim_id,
        "estimate_saved",
        {
            "source": source,
            "part_count": len(parts),
            "parts_total": str(parts_total),
            "labour_cost": str(labour_cost),
            "salvage_value": str(salvage_value),
        },
    )


def load_latest_estimate(database_session, claim_id) -> StoredEstimate | None:
    """An adjuster's assessment always wins over a garage estimate."""
    estimate_row = database_session.execute(
        text(
            "SELECT source, parts, labour_cost, salvage_value FROM repair_estimates "
            "WHERE claim_id = :claim_id "
            "ORDER BY (source = 'adjuster_assessment') DESC, created_at DESC LIMIT 1"
        ),
        {"claim_id": claim_id},
    ).one_or_none()
    if estimate_row is None:
        return None
    parts = tuple(
        PartLine(part["description"], part["part_type"], Decimal(part["cost"]))
        for part in estimate_row.parts
    )
    return StoredEstimate(
        estimate_row.source,
        RepairEstimate(
            parts,
            Decimal(str(estimate_row.labour_cost)),
            Decimal(str(estimate_row.salvage_value)),
        ),
    )