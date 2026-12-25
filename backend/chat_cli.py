import argparse
import os
from datetime import date

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from app.identity import IdentityVerificationError, start_claim
from app.agents.conversation import handle_claimant_message
from app.identity import IdentityVerificationError
from app.llm.client import build_default_client


def latest_failure_detail(database_session: Session, claim_id: str):
    failure_row = database_session.execute(
        text(
            "SELECT payoad from claim_events"
            "WHERE claim_id= :claim_id AND event_type = 'model_call_failed' "
            "ORDER BY id DESC LIMIT 1"
        ),
        {"claim_id": claim_id},
    ).one_or_none()
    return failure_row.payload if failure_row else None


def main() -> None:
    load_dotenv()
    argument_parser = argparse.ArgumentParser()
    argument_parser.add_argument("--production", action="store_true")
    argument_parser.add_argument("--today", default=None, help="YYYY-MM-DD, default: real today")
    arguments = argument_parser.parse_args()

    today = date.fromisoformat(arguments.today) if arguments.today else date.today()
    database_url = os.environ["DATABASE_URL" if arguments.production else "TEST_DATABASE_URL"]
    engine = create_engine(
        database_url.replace("postgresql://", "postgresql+psycopg://"), pool_pre_ping=True
    )

    os.environ["LLM_MODE"] = "record"  # real calls, saved as cassettes in tests/cassettes
    llm_client = build_default_client()
    print(f"Model: {llm_client.model} | mode: record | today: {today}")

    with Session(engine) as database_session:
        print("\nIdentity check (try: MOT-2026-0001 / DL-01-AB-1234 / Rahul Verma)")
        policy_id = input("Policy ID: ")
        vehicle_registration = input("Vehicle registration: ")
        holder_name = input("Policy holder name: ")
        try:
            claim_id = start_claim(
                database_session, policy_id, vehicle_registration, holder_name, reported_on=today
            )
        except IdentityVerificationError as error:
            print(error)
            return
        database_session.commit()
        print(f"\nVerified. Claim {claim_id}. Type 'quit' to stop.\n")

        while True:
            message_text = input("You: ").strip()
            if message_text.lower() in ("quit", "exit"):
                break
            if not message_text:
                continue
            try:
                agent_reply = handle_claimant_message(
                    database_session, llm_client, claim_id, message_text, today
                )
                database_session.commit()
            except ValueError as error:
                database_session.rollback()
                print(f"[not sent] {error}")
                continue
            print(f"\nAssistant: {agent_reply.reply_text}\n")
            fallback_text = (
                agent_reply.fallback_reason.value
                if agent_reply.fallback_reason
                else "none"
            )
            print(
                f"  [saved: {list(agent_reply.saved_fields)} | "
                f"rejected: {list(agent_reply.rejected_fields)} | "
                f"missing: {list(agent_reply.missing_fields)} | "
                f"fallback: {fallback_text}]"
            )
            if agent_reply.needs_human:
                print(f"  [model problem: {latest_failure_detail(database_session, claim_id)}]")
            print()

        print(f"\nClaim id for inspection: {claim_id}")


if __name__ == "__main__":
    main()