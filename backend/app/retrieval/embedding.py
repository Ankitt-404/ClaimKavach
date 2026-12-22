from functools import lru_cache

from fastembed import TextEmbedding

EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIMENSIONS = 384


@lru_cache(maxsize=1)
def get_embedding_model() -> TextEmbedding:
    return TextEmbedding(model_name=EMBEDDING_MODEL_NAME)


def embed_passages(passage_texts: list[str]) -> list[list[float]]:
    return [vector.tolist() for vector in get_embedding_model().embed(passage_texts)]


def embed_query(query_text: str) -> list[float]:
    # query_embed adds the retrieval instruction that bge models expect for queries
    return list(get_embedding_model().query_embed(query_text))[0].tolist()


def to_vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"