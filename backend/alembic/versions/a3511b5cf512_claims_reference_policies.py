"""claims reference policies

Revision ID: a3511b5cf512
Revises: ed9cb56e1115
Create Date: 2026-12-20 13:07:29.614658

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3511b5cf512'
down_revision: Union[str, Sequence[str], None] = 'ed9cb56e1115'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
