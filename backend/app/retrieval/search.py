from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.retrieval.embedding import embed_query, to_vector_literal

# Starting guess. Tune it on the labelled set; do not leave it untested.
MINIMUM_CONFIDENT_SIMILARITY = 0.55


@dataclass(frozen=True)
class ClauseMatch:
    clause_number: str
    heading: str
    clause_text: str
    page: int
    is_exclusion: bool
    similarity: float


@dataclass(frozen=True)
class ClauseSearchResult:
    supporting_clauses: tuple[ClauseMatch, ...]
    exclusion_clauses: tuple[ClauseMatch, ...]
    is_confident: bool


BEST_MATCHES_QUERY = text(
    """
    SELECT clause_number, heading, clause_text, page, is_exclusion,
           1 - (embedding <=> CAST(:query_vector AS vector)) AS similarity
    FROM policy_clauses
    WHERE policy_id = :policy_id
    ORDER BY embedding <=> CAST(:query_vector AS vector)
    LIMIT :top_k
    """
)

EXCLUSIONS_QUERY = text(
    """
    SELECT clause_number, heading, clause_text, page, is_exclusion,
           1 - (embedding <=> CAST(:query_vector AS vector)) AS similarity
    FROM policy_clauses
    WHERE policy_id = :policy_id AND is_exclusion
    ORDER BY clause_number
    """
)


def _to_match(row) -> ClauseMatch:
    return ClauseMatch(
        clause_number=row.clause_number,
        heading=row.heading,
        clause_text=row.clause_text,
        page=row.page,
        is_exclusion=row.is_exclusion,
        similarity=float(row.similarity),
    )


def find_clauses(
    database_session: Session, policy_id: str, query_text: str, top_k: int = 3
) -> ClauseSearchResult:
    query_parameters = {
        "query_vector": to_vector_literal(embed_query(query_text)),
        "policy_id": policy_id,
    }
    best_rows = database_session.execute(
        BEST_MATCHES_QUERY, {**query_parameters, "top_k": top_k}
    ).all()
    exclusion_rows = database_session.execute(EXCLUSIONS_QUERY, query_parameters).all()

    supporting_clauses = tuple(_to_match(row) for row in best_rows)
    # Exclusions are always returned, whatever their similarity score
    exclusion_clauses = tuple(_to_match(row) for row in exclusion_rows)
    is_confident = (
        bool(supporting_clauses)
        and supporting_clauses[0].similarity >= MINIMUM_CONFIDENT_SIMILARITY
    )
    return ClauseSearchResult(supporting_clauses, exclusion_clauses, is_confident)