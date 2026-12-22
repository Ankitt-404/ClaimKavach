from evals.retrieval_cases import LABELLED_QUESTIONS, OFF_TOPIC_QUESTIONS, NEAR_MISS_QUESTIONS
from app.retrieval.search import find_clauses
POLICY_ID = "MOT-2026-0001"


def test_retrieval_accuracy_on_labelled_questions(database_session):
    top_one_hits = 0
    top_three_hits = 0
    misses = []

    for question, expected_clause in LABELLED_QUESTIONS:
        search_result = find_clauses(database_session, POLICY_ID, question, top_k=3)
        ranked_numbers = [match.clause_number for match in search_result.supporting_clauses]
        if ranked_numbers[:1] == [expected_clause]:
            top_one_hits += 1
        if expected_clause in ranked_numbers:
            top_three_hits += 1
        else:
            misses.append((question, expected_clause, ranked_numbers))

    question_count = len(LABELLED_QUESTIONS)
    top_one_accuracy = top_one_hits / question_count
    top_three_accuracy = top_three_hits / question_count
    print(f"\ntop-1 accuracy: {top_one_accuracy:.2%}, top-3 accuracy: {top_three_accuracy:.2%}")
    for miss in misses:
        print("MISS:", miss)

    assert top_three_accuracy >= 0.85
    assert top_one_accuracy >= 0.60


def test_exclusions_are_always_returned(database_session):
    search_result = find_clauses(database_session, POLICY_ID, "Someone stole my car", top_k=1)
    exclusion_numbers = {match.clause_number for match in search_result.exclusion_clauses}
    assert exclusion_numbers == {"2.1", "2.2", "2.3"}


def test_print_similarity_ranges(database_session):
    def top_similarity(question):
        search_result = find_clauses(database_session, POLICY_ID, question)
        return search_result.supporting_clauses[0].similarity

    in_scope = [top_similarity(question) for question, _ in LABELLED_QUESTIONS]
    out_of_scope = [top_similarity(question) for question in OFF_TOPIC_QUESTIONS]
    print(f"\nin-scope top-1:     min {min(in_scope):.3f}  max {max(in_scope):.3f}")
    print(f"out-of-scope top-1: min {min(out_of_scope):.3f}  max {max(out_of_scope):.3f}")

def test_threshold_sweep(database_session):
    def top_similarity(question):
        search_result = find_clauses(database_session, POLICY_ID, question)
        return search_result.supporting_clauses[0].similarity

    valid_scores = [top_similarity(question) for question, _ in LABELLED_QUESTIONS]
    off_topic_scores = [top_similarity(question) for question in OFF_TOPIC_QUESTIONS]
    near_miss_scores = [top_similarity(question) for question in NEAR_MISS_QUESTIONS]

    def accepted_share(scores, threshold):
        return sum(score >= threshold for score in scores) / len(scores)

    print("\nthreshold   valid   off-topic   near-miss")
    for threshold in (0.50, 0.55, 0.58, 0.60, 0.64, 0.68, 0.70):
        print(
            f"{threshold:.2f}      {accepted_share(valid_scores, threshold):5.0%}"
            f"   {accepted_share(off_topic_scores, threshold):7.0%}"
            f"   {accepted_share(near_miss_scores, threshold):7.0%}"
        )
