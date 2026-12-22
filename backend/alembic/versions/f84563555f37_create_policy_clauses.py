"""create policy_clauses

Revision ID: f84563555f37
Revises: a3511b5cf512
Create Date: 2026-12-21 09:45:53.300944

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f84563555f37'
down_revision: Union[str, Sequence[str], None] = 'a3511b5cf512'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """ CREATE TABLE policy_clauses (
        id BIGSERIAL PRIMARY KEY,
        policy_id VARCHAR NOT NULL REFERENCES policies(id),
        clause_number VARCHAR NOT NULL,
        page INTEGER NOT NULL,
        heading VARCHAR NOT NULL,
        clause_text VARCHAR NOT NULL,
        is_exclusion BOOLEAN NOT NULL DEFAULT FALSE,
        embedding vector(384) NOT NULL,
        embedding_model VARCHAR NOT NULL,
        UNIQUE (policy_id, clause_number)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_policy_clauses_embedding "
        "ON policy_clauses USING hnsw (embedding vector_cosine_ops)"
    )



def downgrade():
    op.execute("DROP INDEX ix_policy_clauses_embedding")
    op.execute("DROP TABLE policy_clauses")