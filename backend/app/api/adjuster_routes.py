from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.dependencies import get_database_session, require_adjuster

router = APIRouter(prefix="/adjuster", tags=["adjuster"])


class QueueItem(BaseModel):
    id: str
    policy_id: str
    state: str
    created_at: datetime
    updated_at: datetime


@router.get("/claims", response_model=list[QueueItem])
def list_claims_waiting_for_review(
    limit: int = Query(50, ge=1, le=200),
    current_user=Depends(require_adjuster),
    database_session: Session = Depends(get_database_session),
):
    claim_rows = database_session.execute(
        text(
            "SELECT id, policy_id, state, created_at, updated_at FROM claims "
            "WHERE state = 'under_review' ORDER BY updated_at ASC LIMIT :limit"
        ),
        {"limit": limit},
    ).all()
    return [
        QueueItem(
            id=str(claim_row.id),
            policy_id=claim_row.policy_id,
            state=claim_row.state,
            created_at=claim_row.created_at,
            updated_at=claim_row.updated_at,
        )
        for claim_row in claim_rows
    ]