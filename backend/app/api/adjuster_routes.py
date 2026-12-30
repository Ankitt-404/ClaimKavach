from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from decimal import Decimal
from fastapi import Response

from app.decision_report import (
    ReportNotAvailableError,
    build_decision_report_pdf,
    load_decision_report_data,
)

from app.api.estimate_schemas import EstimateInput
from app.assessment import assess_claim, load_latest_assessment
from app.estimates import ADJUSTER_ASSESSMENT
from app.api.dependencies import get_database_session, require_adjuster
from app.claim_details import load_current_details
from app.state_machine import (
    ClaimNotFoundError,
    InvalidTransitionError,
    PermissionDeniedError,
    ReasonRequiredError,
    transition_claim,
)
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

class ReportLineView(BaseModel):
    text: str
    source_ids: list[str]

class ReportView(BaseModel):
    lines: list[ReportLineView]
    sources: dict[str, str]
    rejected_line_count: int
    failure_reason: str | None

class ConversationTurn(BaseModel):
    speaker: str
    text: str

class AdjusterClaimDetail(BaseModel):
    id: str
    policy_id: str
    state: str
    created_at: datetime
    updated_at: datetime
    details: dict[str, str]
    report: ReportView | None
    conversation: list[ConversationTurn]
    assessment: dict | None = None

@router.get("/claims/{claim_id}", response_model=AdjusterClaimDetail)
def get_claim_for_review(
    claim_id: str,
    current_user= Depends(require_adjuster),
    database_session : Session = Depends(get_database_session),
    ):
        claim_row = database_session.execute(
              text(
              "SELECT id, policy_id, state, created_at, updated_at FROM claims "
              "WHERE id = :claim_id"
            ),
            {"claim_id": claim_id},
        ).one_or_none()
        if claim_row is None:
            raise HTTPException(status_code=404, detail="Claim not found")
        
        current_details = load_current_details(database_session, str(claim_row.id))

        report_payload = database_session.execute(
            text(
                 "SELECT payload FROM claim_events "
                 "WHERE claim_id = :claim_id AND event_type = 'report_compiled' "
                 "ORDER BY id DESC LIMIT 1" 
            ),
            {"claim_id": claim_id},
        ).scalar_one_or_none()
        report_view = None

        if report_payload is not None:
            report_view = ReportView(
                lines=[
                    ReportLineView(text=line["text"], source_ids=(line["source_ids"]))
                    for line in report_payload["lines"]
                ], 
                sources=report_payload["sources"],
                rejected_line_count=len(report_payload["rejected"]),
                failure_reason=report_payload["failure_reason"],
            )

        conversation_rows = database_session.execute(
            text(
                "SELECT event_type, payload->>'text' AS message_text FROM claim_events "
                "WHERE claim_id = :claim_id "
                "AND event_type IN ('claimant_message', 'agent_reply') ORDER BY id"
            ),
            {"claim_id": claim_id},
        ).all()
        speakers = {"claimant_message": "claimant", "agent_reply": "assistant"}

        return AdjusterClaimDetail(
        id=str(claim_row.id),
        policy_id=claim_row.policy_id,
        state=claim_row.state,
        created_at=claim_row.created_at,
        updated_at=claim_row.updated_at,
        details={name: str(detail.field_value) for name, detail in current_details.items()},
        report=report_view,
        conversation=[
            ConversationTurn(speaker=speakers[row.event_type], text=row.message_text or "")
            for row in conversation_rows
        ],
        assessment=load_latest_assessment(database_session, claim_id),
    )


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "partially_approved", "rejected", "needs_documents"]
    reason: str = Field(min_length=1, max_length=2000)


class DecisionResponse(BaseModel):
    claim_id: str
    state: str


@router.post("/claims/{claim_id}/decision", response_model=DecisionResponse)
def decide_claim(
    claim_id: str,
    decision_request: DecisionRequest,
    current_user=Depends(require_adjuster),
    database_session: Session = Depends(get_database_session),
):
    # The role comes from the database record behind the token, never from the request
    try:
        transition_claim(
            database_session,
            claim_id,
            decision_request.decision,
            "adjuster",
            current_user.user_id,
            reason=decision_request.reason,
        )
    except ClaimNotFoundError:
        database_session.rollback()
        raise HTTPException(status_code=404, detail="Claim not found")
    except InvalidTransitionError:
        database_session.rollback()
        raise HTTPException(status_code=409, detail="This claim is not waiting for a decision.")
    except ReasonRequiredError:
        database_session.rollback()
        raise HTTPException(status_code=422, detail="A decision needs a reason.")
    except PermissionDeniedError:
        database_session.rollback()
        raise HTTPException(status_code=403, detail="Not allowed.")
    database_session.commit()
    return DecisionResponse(claim_id=claim_id, state=decision_request.decision)

class AssessmentResponse(BaseModel):
    claim_id: str
    source: str
    payable_amount: Decimal
    is_total_loss: bool


@router.post("/claims/{claim_id}/estimate", status_code=201, response_model=AssessmentResponse)
def save_adjuster_assessment(
    claim_id: str,
    estimate_input: EstimateInput,
    current_user=Depends(require_adjuster),
    database_session: Session = Depends(get_database_session),
):
    claim_row = database_session.execute(
        text("SELECT id, state, policy_id FROM claims WHERE id = :claim_id FOR UPDATE"),
        {"claim_id": claim_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim_row.state != "under_review":
        raise HTTPException(
            status_code=409, detail="An assessment can only be added while the claim is under review."
        )
    calculation = assess_claim(
        database_session,
        str(claim_row.id),
        str(claim_row.policy_id),
        current_user.user_id,
        estimate_input,
    )
    database_session.commit()
    return AssessmentResponse(
        claim_id=str(claim_row.id),
        source=ADJUSTER_ASSESSMENT,
        payable_amount=calculation.payable_amount,
        is_total_loss=calculation.is_total_loss,
    )

@router.get("/claims/{claim_id}/decision-report.pdf")
def download_decision_report(
    claim_id: str,
    current_user=Depends(require_adjuster),
    database_session: Session = Depends(get_database_session),
):
    try:
        report_data = load_decision_report_data(database_session, claim_id)
    except ReportNotAvailableError as not_available:
        raise HTTPException(status_code=409, detail=str(not_available))
    if report_data is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return Response(
        content=build_decision_report_pdf(report_data),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="decision-report-{report_data.claim_id}.pdf"'
        },
    )
