"""create repair estimates

Revision ID: 6be883d5df10
Revises: e854e9c917d6
Create Date: 2026-12-28 18:00:41.985663

"""
revision = "6be883d5df10"
down_revision = "e854e9c917d6"
branch_labels = None
depends_on = None

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

CLAIM_ID_TYPE = sa.String()

def upgrade() -> None:
    op.create_table(
        "repair_estimates",
        sa.Column("id", sa.Text(), primary_key=True, server_default=sa.text("gen_random_uuid()::text")),
        sa.Column("claim_id", CLAIM_ID_TYPE, sa.ForeignKey("claims.id"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("parts", postgresql.JSONB(), nullable=False),
        sa.Column("labour_cost", sa.Numeric(12, 2), nullable=False),
        sa.Column("salvage_value", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("created_by", sa.Text(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "source IN ('garage_estimate', 'adjuster_assessment')",
            name="ck_repair_estimates_source",
        ),
        sa.CheckConstraint(
            "labour_cost >= 0 AND salvage_value >= 0", name="ck_repair_estimates_amounts"
        ),
    )
    op.create_index("ix_repair_estimates_claim_id", "repair_estimates", ["claim_id"])
    op.execute(
        """
        CREATE FUNCTION reject_repair_estimate_changes() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'repair_estimates is append-only';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER repair_estimates_append_only
        BEFORE UPDATE OR DELETE ON repair_estimates
        FOR EACH ROW EXECUTE FUNCTION reject_repair_estimate_changes()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER repair_estimates_append_only ON repair_estimates")
    op.execute("DROP FUNCTION reject_repair_estimate_changes()")
    op.drop_index("ix_repair_estimates_claim_id", table_name="repair_estimates")
    op.drop_table("repair_estimates")