"""create_policies

Revision ID: ed9cb56e1115
Revises: 2247c0ea6dbd
Create Date: 2026-12-20 13:04:59.495501

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'ed9cb56e1115'
down_revision: Union[str, Sequence[str], None] = '2247c0ea6dbd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade():
    op.create_table(
        "policies",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("holder_name", sa.String, nullable=False),
        sa.Column("vehicle_registration", sa.String, nullable=False),
        sa.Column("vehicle_make", sa.String, nullable=False),
        sa.Column("vehicle_model", sa.String, nullable=False),
        sa.Column("vehicle_year", sa.Integer, nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("idv", sa.Numeric(12, 2), nullable=False),
        sa.Column("compulsory_deductible", sa.Numeric(12, 2), nullable=False),
        sa.Column("voluntary_deductible", sa.Numeric(12, 2), nullable=False),
        sa.Column("zero_depreciation", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("engine_protect", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("roadside_assistance", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("ncb_percent", sa.Integer, nullable=False, server_default="0"),
        sa.Column("reporting_limit_days", sa.Integer, nullable=False, server_default="7"),
        sa.Column("police_report_threshold", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "depreciation_rates",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.CheckConstraint("end_date > start_date", name="ck_policies_dates"),
        sa.CheckConstraint("idv > 0", name="ck_policies_idv_positive"),
    )
    op.create_index("ix_policies_vehicle_registration", "policies", ["vehicle_registration"])


def downgrade():
    op.drop_index("ix_policies_vehicle_registration", table_name="policies")
    op.drop_table("policies")