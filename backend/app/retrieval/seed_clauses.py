from sqlalchemy import text

from app.db import SessionLocal
from app.retrieval.clause_data import CLAUSES
from app.retrieval.embedding import (
    EMBEDDING_MODEL_NAME,
    embed_passages,
    to_vector_literal,
)

INSERT_CLAUSE = text(
    """
    INSERT INTO policy_clauses (
        policy_id, clause_number, page, heading, clause_text,
        is_exclusion, embedding, embedding_model
    ) VALUES (
        :policy_id, :clause_number, :page, :heading, :clause_text,
        :is_exclusion, CAST(:embedding AS vector), :embedding_model
    )
    ON CONFLICT (policy_id, clause_number) DO NOTHING
    """
)


def seed_clauses() -> None:
    passage_texts = [f"{clause.heading}. {clause.text}" for clause in CLAUSES]
    clause_vectors = embed_passages(passage_texts)  # embedded once, reused per policy
    inserted_count = 0

    with SessionLocal() as database_session:
        policy_ids = database_session.execute(
            text("SELECT id FROM policies ORDER BY id")
        ).scalars().all()
        for policy_id in policy_ids:
            for clause, clause_vector in zip(CLAUSES, clause_vectors):
                insert_result = database_session.execute(
                    INSERT_CLAUSE,
                    {
                        "policy_id": policy_id,
                        "clause_number": clause.number,
                        "page": clause.page,
                        "heading": clause.heading,
                        "clause_text": clause.text,
                        "is_exclusion": clause.is_exclusion,
                        "embedding": to_vector_literal(clause_vector),
                        "embedding_model": EMBEDDING_MODEL_NAME,
                    },
                )
                inserted_count += insert_result.rowcount
        database_session.commit()

    print(f"Inserted {inserted_count} clause rows for {len(policy_ids)} policies.")


if __name__ == "__main__":
    seed_clauses()