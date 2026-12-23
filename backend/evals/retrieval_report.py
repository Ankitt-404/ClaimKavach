import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.retrieval.search import find_clauses
from evals.retrieval_cases import (
    LABELLED_QUESTIONS,
    NEAR_MISS_QUESTIONS,
    OFF_TOPIC_QUESTIONS,
)
THRESHOLDS_TO_SWEEP = [0.55, 0.64, 0.70]

DEMO_POLICY_ID = "MOT-2026-0001"



def build_test_engine():
    load_dotenv()
    connection_url = os.environ["TEST_DATABASE_URL"]
    if connection_url.startswith("postgresql://"):
        connection_url = connection_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(connection_url, pool_pre_ping=True)

def top_similarity(database_session: Session, question : str) ->float:
    search_result = find_clauses(database_session, DEMO_POLICY_ID, question)
    if not search_result.supporting_clauses:
        return 0.0
    return search_result.supporting_clauses[0].similarity


def collect_similarities(database_session: Session) -> dict[str, list[float]]:
    return {
        "valid": [top_similarity(database_session, question) for question, _ in LABELLED_QUESTIONS],
        "off-topic": [top_similarity(database_session, question) for question in OFF_TOPIC_QUESTIONS],
        "near-miss": [top_similarity(database_session, question) for question in NEAR_MISS_QUESTIONS],
    }

def print_similarity_ranges(similarity_groups: dict[str, list[float]]) -> None:
    for group_name, similarities in similarity_groups.items():
        print(
            f"{group_name:<10} top-1 similarity: "
            f"min {min(similarities):.3f}  max {max(similarities):.3f}  (n={len(similarities)})"
        )

def print_threshold_sweep(similarity_groups: dict[str, list[float]]) -> None:
    print(f"{'threshold':<10}" + "".join(f"{name + ' accepted':>20}" for name in similarity_groups))
    for threshold in THRESHOLDS_TO_SWEEP:
        row = f"{threshold:<10.2f}"
        for similarities in similarity_groups.values():
            accepted_share = sum(1 for value in similarities if value >= threshold) / len(similarities)
            row += f"{accepted_share:>20.0%}"
        print(row)

def main() -> None:
    test_engine = build_test_engine()
    with Session(test_engine) as database_session:
            similarity_groups = collect_similarities(database_session)
    print("=== Similarity Ranges ===")
    print_similarity_ranges(similarity_groups)
    print()
    print("===Threshold to sweep (share of questions accepted as confident)===")
    print_threshold_sweep(similarity_groups)


if __name__ == "__main__":
    main()