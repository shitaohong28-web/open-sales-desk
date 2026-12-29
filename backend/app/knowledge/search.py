import re
from typing import Iterable, Optional

from ..models import KnowledgeChunk, KnowledgeEmbedding
from .vector_search import vector_scores


STOPWORDS = {
    "the", "and", "for", "with", "from", "this", "that", "your", "our",
    "can", "could", "would", "please", "need", "want", "about",
}


def _tokens(query: str) -> list[str]:
    raw = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_-]*|[\u4e00-\u9fff]{2,}", query)
    return list(dict.fromkeys(
        token.lower() for token in raw
        if len(token) >= 2 and token.lower() not in STOPWORDS
    ))


def _contains(text: str, token: str) -> bool:
    if re.fullmatch(r"[a-z0-9_-]+", token):
        return bool(re.search(rf"\b{re.escape(token)}\b", text))
    return token in text


def _keyword_raw_score(chunk: KnowledgeChunk, tokens: list[str]) -> float:
    content = chunk.content.lower()
    keywords = chunk.keywords.lower()
    name = chunk.document.name.lower()
    score = 0.0
    for token in tokens:
        if not (
            _contains(content, token)
            or _contains(keywords, token)
            or _contains(name, token)
        ):
            continue
        score += min(40, content.count(token) * 6)
        if _contains(keywords, token):
            score += 15
        if _contains(name, token):
            score += 10
    return score


def search_documents(
    chunks: Iterable[KnowledgeChunk],
    query: str,
    limit: int = 5,
    category: Optional[str] = None,
    mode: str = "keyword",
    embeddings: Optional[Iterable[KnowledgeEmbedding]] = None,
    query_embedding: Optional[list[float]] = None,
    keyword_weight: float = 0.3,
    vector_weight: float = 0.5,
    importance_weight: float = 0.2,
    minimum_score: float = 0,
) -> list[dict]:
    candidates = [
        chunk for chunk in chunks
        if not category or chunk.category == category
    ]
    tokens = _tokens(query)
    raw_keyword = {
        chunk.id: _keyword_raw_score(chunk, tokens) for chunk in candidates
    }
    keyword_max = max(raw_keyword.values(), default=0.0)
    keyword = {
        chunk_id: (score / keyword_max * 100 if keyword_max else 0.0)
        for chunk_id, score in raw_keyword.items()
    }
    vector = vector_scores(embeddings or [], query_embedding or [])
    importance_map = {"HIGH": 100.0, "MEDIUM": 50.0, "LOW": 0.0}

    results = []
    for chunk in candidates:
        keyword_score = keyword.get(chunk.id, 0.0)
        vector_score = vector.get(chunk.id, 0.0)
        importance_score = importance_map.get(chunk.importance, 0.0)
        if mode == "keyword":
            score = keyword_score
            if score <= 0:
                continue
        elif mode == "vector":
            score = vector_score
            if chunk.id not in vector or score <= 0:
                continue
        else:
            if keyword_score <= 0 and chunk.id not in vector:
                continue
            score = (
                keyword_score * keyword_weight
                + vector_score * vector_weight
                + importance_score * importance_weight
            )
            if score < minimum_score:
                continue
        results.append({
            "chunk_id": chunk.id,
            "document_id": chunk.document_id,
            "document_name": chunk.document.name,
            "file_type": chunk.document.file_type,
            "content": chunk.content,
            "category": chunk.category,
            "importance": chunk.importance,
            "keywords": chunk.keywords,
            "score": round(score, 2),
            "keyword_score": round(keyword_score, 2),
            "vector_score": round(vector_score, 2),
            "importance_score": round(importance_score, 2),
            "mode": mode,
        })
    return sorted(results, key=lambda item: (-item["score"], item["chunk_id"]))[:limit]
