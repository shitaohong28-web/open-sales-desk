import json
import math
from typing import Iterable

from ..models import KnowledgeEmbedding


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


def vector_scores(
    embeddings: Iterable[KnowledgeEmbedding],
    query_embedding: list[float],
) -> dict[int, float]:
    scores = {}
    for record in embeddings:
        if record.status != "READY":
            continue
        try:
            vector = [float(value) for value in json.loads(record.embedding)]
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        similarity = cosine_similarity(query_embedding, vector)
        scores[record.chunk_id] = max(0.0, min(100.0, similarity * 100))
    return scores
