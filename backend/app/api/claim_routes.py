from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session
from datetime import datetime
from app.api.dependencies import get_database_session, require_claimant
from app.identity import IdentityVerificationError, start_claim
from app.agents.conversation import MAX_MESSAGE_LENGTH, handle_claimant_message
from app.api.dependencies import get_database_session, get_llm_client, require_claimant
from app.llm.client import SpendCapExceededError, LlmUnavailableError
from sqlalchemy.exc import OperationalError
from app.claim_details import load_current_details
from app.state_machine import InvalidTransitionError, PermissionDeniedError, transition_claim
from decimal import Decimal
from fastapi import File, UploadFile
from app.events import record_event
from app.agents.estimate_reader import draft_estimate_from_pdf_text
from app.pdf_text import MAX_PDF_BYTES, PdfRejectedError, extract_pdf_text
from app.api.estimate_schemas import EstimateInput
from app.estimates import GARAGE_ESTIMATE, save_estimate
from app.submission import submit_claim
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
    message_from_adjuster: str | None = None
    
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
    message_from_adjuster = None
    if claim_row.state == "needs_documents":
        message_from_adjuster = database_session.execute(
            text(
                "SELECT reason FROM decisions "
                "WHERE claim_id = :claim_id AND decision = 'needs_documents' "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"claim_id": str(claim_row.id)},
        ).scalar_one_or_none()
    return ClaimResponse(
        id=str(claim_row.id),
        policy_id=claim_row.policy_id,
        state=claim_row.state,
        created_at=claim_row.created_at,
        updated_at=claim_row.updated_at,
        message_from_adjuster=message_from_adjuster
        
    )
class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)


class MessageResponse(BaseModel):
    reply_text: str
    citation_clause_number: str | None
    saved_fields: list[str]
    missing_fields: list[str]
    needs_human: bool
    ready_to_submit: bool
    details_so_far: dict[str, str]


@router.post("/{claim_id}/messages", response_model=MessageResponse)
def send_message(
    claim_id: str,
    message_request: MessageRequest,
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
    llm_client=Depends(get_llm_client),
):
    claim_row = database_session.execute(
        text(
            "SELECT id, state FROM claims "
            "WHERE id = :claim_id AND claimant_user_id = :user_id"
        ),
        {"claim_id": claim_id, "user_id": current_user.user_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim_row.state != "collecting":
        raise HTTPException(status_code=409, detail="This claim is no longer accepting messages.")

    try:
        agent_reply = handle_claimant_message(
            database_session, llm_client, str(claim_row.id), message_request.message
        )
    except ValueError as error:
        database_session.rollback()
        raise HTTPException(status_code=422, detail=str(error))
    except SpendCapExceededError:
        database_session.rollback()
        raise HTTPException(
            status_code=429, detail="Too many requests for this claim. Try again later."
        )
    database_session.commit()
    current_details = load_current_details(database_session, str(claim_row.id))
    return MessageResponse(
            reply_text=agent_reply.reply_text,
            citation_clause_number=agent_reply.citation_clause_number,
            saved_fields=list(agent_reply.saved_fields),
            missing_fields=list(agent_reply.missing_fields),
            needs_human=agent_reply.needs_human,
            ready_to_submit=not agent_reply.missing_fields,
            details_so_far={
                name: str(detail.field_value) for name, detail in current_details.items()
            },
        )

class SubmitResponse(BaseModel):
    state: str
    outcome: str


@router.post("/{claim_id}/submit", response_model=SubmitResponse)
def submit_claim_for_review(
    claim_id: str,
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
    llm_client=Depends(get_llm_client),
):
    # FOR UPDATE: a second simultaneous submit waits here, then sees the new state
    claim_row = database_session.execute(
        text(
            "SELECT id, policy_id, state FROM claims "
            "WHERE id = :claim_id AND claimant_user_id = :user_id FOR UPDATE"
        ),
        {"claim_id": claim_id, "user_id": current_user.user_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim_row.state != "collecting":
        raise HTTPException(status_code=409, detail="This claim has already been submitted.")

    try:
        result = submit_claim(
            database_session, llm_client, str(claim_row.id), claim_row.policy_id
        )
    except SpendCapExceededError:
        database_session.rollback()
        raise HTTPException(
            status_code=429, detail="Too many requests for this claim. Try again later."
        )
    except LlmUnavailableError:
        database_session.rollback()
        
        raise HTTPException(
            status_code=503, detail="The service is busy right now. Please try again shortly."
        )
    except OperationalError:
        database_session.rollback()
        raise HTTPException(
            status_code=503, detail="The service is busy right now. Please try again shortly."
        )
    database_session.commit()
    

    if result["outcome"] == "needs_information":
        raise HTTPException(
            status_code=409,
            detail="Some required details are still missing. Keep chatting to provide them.",
        )
    final_state = database_session.execute(
        text("SELECT state FROM claims WHERE id = :claim_id"),
        {"claim_id": str(claim_row.id)},
    ).scalar_one()
    return SubmitResponse(state=final_state, outcome=result["outcome"])

class ReopenResponse(BaseModel):
    claim_id: str
    state: str


@router.post("/{claim_id}/reopen", response_model=ReopenResponse)
def reopen_claim(
    claim_id: str,
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
):
    claim_row = database_session.execute(
        text(
            "SELECT id, state FROM claims "
            "WHERE id = :claim_id AND claimant_user_id = :user_id FOR UPDATE"
        ),
        {"claim_id": claim_id, "user_id": current_user.user_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim_row.state != "needs_documents":
        raise HTTPException(
            status_code=409, detail="This claim is not waiting for more information."
        )
    try:
        transition_claim(
            database_session,
            str(claim_row.id),
            "collecting",
            "claimant",
            current_user.user_id,
        )
    except (InvalidTransitionError, PermissionDeniedError):
        database_session.rollback()
        raise HTTPException(
            status_code=409, detail="This claim is not waiting for more information."
        )
    database_session.commit()
    return ReopenResponse(claim_id=str(claim_row.id), state="collecting")

class ClaimListItem(BaseModel):
    id: str
    policy_id: str
    state: str
    created_at: datetime
    updated_at: datetime


@router.get("", response_model=list[ClaimListItem])
def list_my_claims(
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
):
    claim_rows = database_session.execute(
        text(
            "SELECT id, policy_id, state, created_at, updated_at FROM claims "
            "WHERE claimant_user_id = :user_id ORDER BY created_at DESC LIMIT 100"
        ),
        {"user_id": current_user.user_id},
    ).all()
    return [
        ClaimListItem(
            id=str(claim_row.id),
            policy_id=claim_row.policy_id,
            state=claim_row.state,
            created_at=claim_row.created_at,
            updated_at=claim_row.updated_at,
        )
        for claim_row in claim_rows
    ]

class EstimateSavedResponse(BaseModel):
    claim_id: str
    source: str
    parts_total: Decimal
    labour_cost: Decimal
    salvage_value: Decimal


@router.post("/{claim_id}/estimate", status_code=201, response_model=EstimateSavedResponse)
def save_garage_estimate(
    claim_id: str,
    estimate_input: EstimateInput,
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
):
    claim_row = database_session.execute(
        text(
            "SELECT id, state FROM claims "
            "WHERE id = :claim_id AND claimant_user_id = :user_id FOR UPDATE"
        ),
        {"claim_id": claim_id, "user_id": current_user.user_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim_row.state != "collecting":
        raise HTTPException(
            status_code=409,
            detail="An estimate can only be added while the claim is being filled in.",
        )
    parts = estimate_input.to_part_lines()
    save_estimate(
        database_session,
        str(claim_row.id),
        GARAGE_ESTIMATE,
        current_user.user_id,
        parts,
        estimate_input.labour_cost,
        estimate_input.salvage_value,
    )
    database_session.commit()
    return EstimateSavedResponse(
        claim_id=str(claim_row.id),
        source=GARAGE_ESTIMATE,
        parts_total=sum((part.cost for part in parts), Decimal("0")),
        labour_cost=estimate_input.labour_cost,
        salvage_value=estimate_input.salvage_value,
    )

class DraftPartView(BaseModel):
    description: str
    part_type: str
    cost: Decimal


class EstimateDraftResponse(BaseModel):
    parts: list[DraftPartView]
    labour_cost: Decimal | None
    rejected_line_count: int


@router.post("/{claim_id}/estimate/draft", response_model=EstimateDraftResponse)
def draft_estimate_from_upload(
    claim_id: str,
    estimate_pdf: UploadFile = File(...),
    current_user=Depends(require_claimant),
    database_session: Session = Depends(get_database_session),
    llm_client=Depends(get_llm_client),
):
    """Reads an uploaded garage estimate and returns a draft. Nothing is saved as an
    estimate: the claimant checks the draft and confirms it through POST /estimate."""
    claim_row = database_session.execute(
        text("SELECT id, state FROM claims WHERE id = :claim_id AND claimant_user_id = :user_id"),
        {"claim_id": claim_id, "user_id": current_user.user_id},
    ).one_or_none()
    if claim_row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    if claim_row.state != "collecting":
        raise HTTPException(
            status_code=409,
            detail="An estimate can only be added while the claim is being filled in.",
        )
    owned_claim_id = str(claim_row.id)
    # end the read transaction now, so no connection sits idle during the slow model call
    database_session.commit()

    pdf_bytes = estimate_pdf.file.read(MAX_PDF_BYTES + 1)
    try:
        pdf_text = extract_pdf_text(pdf_bytes)
    except PdfRejectedError as rejection:
        raise HTTPException(status_code=422, detail=str(rejection))
    try:
        draft = draft_estimate_from_pdf_text(database_session, llm_client, owned_claim_id, pdf_text)
        record_event(
            database_session,
            owned_claim_id,
            "estimate_draft_created",
            {
                "part_count": len(draft.parts),
                "rejected_line_count": draft.rejected_line_count,
                "labour_found": draft.labour_cost is not None,
            },
        )
        database_session.commit()
    except SpendCapExceededError:
        database_session.commit()
        raise HTTPException(status_code=429, detail="Usage limit reached. Try again later.")
    except LlmUnavailableError:
        database_session.commit()  # keeps the failed-call event
        raise HTTPException(status_code=503, detail="The reader is unavailable. Try again shortly.")
    except OperationalError:
        database_session.rollback()
        raise HTTPException(status_code=503, detail="Temporary database problem. Try again.")
    return EstimateDraftResponse(
        parts=[
            DraftPartView(
                description=part.description, part_type=part.part_type, cost=part.cost
            )
            for part in draft.parts
        ],
        labour_cost=draft.labour_cost,
        rejected_line_count=draft.rejected_line_count,
    )