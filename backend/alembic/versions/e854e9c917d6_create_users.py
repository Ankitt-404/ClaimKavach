"""create users

Revision ID: e854e9c917d6
Revises: f7f3f2458833
Create Date: 2026-12-23 11:11:18.439582

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e854e9c917d6'
down_revision: Union[str, Sequence[str], None] = 'f7f3f2458833'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column(
            "id",
            sa.Text(),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()")
        ),
        sa.CheckConstraint("role IN ('claimant','adjuster')", name="users_role_valid"),
        sa.CheckConstraint("length(btrim(email))> 0", name="users_email_not_blank"),
    )
    op.create_index(
        "ix_users_email_lower","users",[sa.text("lower(email)")],unique=True)
    op.add_column("claims", sa.Column("claimant_user_id", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_claims_claimant_user_id", "claims", "users", ["claimant_user_id"], ["id"]
    )
    op.create_index("ix_claims_claimant_user_id", "claims", ["claimant_user_id"])
    


def downgrade() -> None:
    op.drop_index("ix_claims_claimant_id", table_name="claims")
    op.drop_constraint("fk_claims_claimant_user_id", "claims", type="foreignkey")
    op.drop_column("claims", "claimant_user_id")
    op.drop_index("ix_users_email_lower", table_name="users")
    op.drop_table("users")