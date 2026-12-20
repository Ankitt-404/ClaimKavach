"""create_decisions

Revision ID: 2247c0ea6dbd
Revises: 0d3809bd00a1
Create Date: 2026-12-20 12:54:50.070287

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2247c0ea6dbd'
down_revision: Union[str, Sequence[str], None] = '0d3809bd00a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.create_table(
        "decisions",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "claim_id",
            sa.String,
            sa.ForeignKey("claims.id"),
            nullable=False,
        ),
        sa.Column("decision", sa.String, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("decided_by", sa.String, nullable=False),
        sa.Column("decided_by_role", sa.String, nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'partially_approved', 'rejected', 'needs_documents')",
            name="ck_decisions_decision",
        ),
        sa.CheckConstraint(
            "length(btrim(reason)) > 0",
            name="ck_decisions_reason_not_blank",
        ),
        sa.CheckConstraint(
            "decided_by_role = 'adjuster'",
            name="ck_decisions_adjuster_only",
        ),
    )
    op.create_index("ix_decisions_claim_id", "decisions", ["claim_id"])


def downgrade():
    op.drop_index("ix_decisions_claim_id", table_name="decisions")
    op.drop_table("decisions")
