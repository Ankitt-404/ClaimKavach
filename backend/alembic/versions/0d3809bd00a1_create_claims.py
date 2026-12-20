"""create_claims

Revision ID: 0d3809bd00a1
Revises: 1e589c6690a6
Create Date: 2026-12-20 12:54:21.224455

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0d3809bd00a1'
down_revision: Union[str, Sequence[str], None] = '1e589c6690a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CLAIM_STATES = (
    "collecting",
    "verifying",
    "matched",
    "calculated",
    "reported",
    "under_review",
    "approved",
    "partially_approved",
    "rejected",
    "needs_documents",
)

def upgrade():
    allowed_states = ", ".join(f"'{state}'" for state in CLAIM_STATES)
    op.create_table(
        "claims",
        sa.Column(
            "id",
            sa.String,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("policy_id", sa.String, nullable=False),
        sa.Column("state", sa.String, nullable=False, server_default="collecting"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(f"state IN ({allowed_states})", name="ck_claims_state"),
    )


def downgrade():
    op.drop_table("claims")
