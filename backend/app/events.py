import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def record_event(
    database_session: Session,
    claim_id: str,
    event_type: str,
    payload: dict | None = None,
) -> int:
    """The only function allowed to write is claim_events."""
    insert_statement = text(
        """
        INSERT INTO claim_events (claim_id, event_type, payload) VALUES (:claim_id,:event_type, CAST(:payload AS jsonb))
        RETURNING id
        """
    )

    insert_result = database_session.execute(
        insert_statement,
        {
            "claim_id": claim_id,
            "event_type": event_type,
            "payload": json.dumps(payload or {}),
        }
    )
    return insert_result.scalar_one()