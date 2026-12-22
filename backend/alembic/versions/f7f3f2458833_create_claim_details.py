"""create claim_details

Revision ID: f7f3f2458833
Revises: f84563555f37
Create Date: 2026-12-22 10:41:11.242015

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa 


# revision identifiers, used by Alembic.
revision: str = 'f7f3f2458833'
down_revision: Union[str, Sequence[str], None] = 'f84563555f37'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute(
        """
        CREATE TABLE claim_details (
            id BIGSERIAL PRIMARY KEY,
            claim_id VARCHAR NOT NULL REFERENCES claims(id),
            field_name VARCHAR NOT NULL,
            field_value TEXT NOT NULL,
            source_type VARCHAR NOT NULL,
            source_reference VARCHAR NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_claim_details_source_type
                CHECK (source_type IN ('chat_message', 'document', 'adjuster', 'system')),
            CONSTRAINT ck_claim_details_source_reference
                CHECK (length(btrim(source_reference)) > 0)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_claim_details_claim_field "
        "ON claim_details (claim_id, field_name, id DESC)"
    )
    op.execute(
        """
        CREATE FUNCTION forbid_claim_detail_changes() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'claim_details is append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER claim_details_block_update_delete
        BEFORE UPDATE OR DELETE ON claim_details
        FOR EACH ROW EXECUTE FUNCTION forbid_claim_detail_changes();
        """
    )
    op.execute(
        """
        CREATE TRIGGER claim_details_block_truncate
        BEFORE TRUNCATE ON claim_details
        FOR EACH STATEMENT EXECUTE FUNCTION forbid_claim_detail_changes();
        """
    )


def downgrade():
    op.execute("DROP TRIGGER claim_details_block_truncate ON claim_details;")
    op.execute("DROP TRIGGER claim_details_block_update_delete ON claim_details;")
    op.execute("DROP FUNCTION forbid_claim_detail_changes();")
    op.execute("DROP INDEX ix_claim_details_claim_field;")
    op.execute("DROP TABLE claim_details;")
