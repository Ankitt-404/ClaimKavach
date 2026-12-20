"""make create_events append only

Revision ID: 1e589c6690a6
Revises: ac213b5f5c57
Create Date: 2026-12-20 11:43:16.047154

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1e589c6690a6'
down_revision: Union[str, Sequence[str], None] = 'ac213b5f5c57'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


from alembic import op


def upgrade():
    op.execute("""
        CREATE FUNCTION forbid_claim_event_changes() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'claim_events is append-only';
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER claim_events_block_update_delete
        BEFORE UPDATE OR DELETE ON claim_events
        FOR EACH ROW EXECUTE FUNCTION forbid_claim_event_changes();
    """)
    op.execute("""
        CREATE TRIGGER claim_events_block_truncate
        BEFORE TRUNCATE ON claim_events
        FOR EACH STATEMENT EXECUTE FUNCTION forbid_claim_event_changes();
    """)


def downgrade():
    op.execute("DROP TRIGGER claim_events_block_truncate ON claim_events;")
    op.execute("DROP TRIGGER claim_events_block_update_delete ON claim_events;")
    op.execute("DROP FUNCTION forbid_claim_event_changes();")
