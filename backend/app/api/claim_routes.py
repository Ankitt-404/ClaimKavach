from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from datetime import datetime
from app.api.dependencies import get_database_session, require_claimant
from app.identity import IdentityVerificationError, start_claim

router = APIRouter(prefix="/claims", tags=["claims"])


class CreateClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_id: str = Field(min_length=1, max_length=50)
    vehicle_registration: str = Field(min_length=1, max_length=20)
    holder_name: str = Field(min_length=1, max_length=100)

class ClaimResponse(BaseModel):
    id: str
    policy_id: str
    state: str
    created_at: datetime
    updated_at: datetime
    
@router.post("", status_code=201)
def create_claim(
    create_request: CreateClaimRequest,
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
):
    try:
        claim_id = start_claim(
            database_session,
            create_request.policy_id,
            create_request.vehicle_registration,
            create_request.holder_name,
            claimant_user_id=current_user.user_id,
        )
    except IdentityVerificationError:
        database_session.rollback()
        raise HTTPException(status_code=400, detail="The details do not match our records.")
    database_session.commit()
    return {"claim_id": str(claim_id)}


@router.get("/{claim_id}", response_model=ClaimResponse)
def get_claim(
    claim_id: str,
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
):
    claim_row = database_session.execute(
        text(
            "SELECT id, policy_id, state, created_at, updated_at FROM claims "
            "WHERE id = :claim_id AND claimant_user_id = :user_id"
        ),
        {"claim_id": claim_id, "user_id": current_user.user_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return ClaimResponse(
        id=str(claim_row.id),
        policy_id=claim_row.policy_id,
        state=claim_row.state,
        created_at=claim_row.created_at,
        updated_at=claim_row.updated_at,
    )