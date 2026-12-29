import hashlib
import json
import math
import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.client import AIServiceError
from ..models import KnowledgeChunk, KnowledgeEmbedding
from ..ai.usage import tracked_ai_call


class EmbeddingService:
    def __init__(self) -> None:
        # Workspace v2 uses only local vectors. Old .env switches cannot trigger billable API calls.
        self.mock = True
        self.model = "mock-hash-embedding-v1"
        self.dimensions = 128

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Embedding input must not be empty.")
        return [self._mock_embedding(text) for text in texts]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]

    def _mock_embedding(self, text: str) -> list[float]:
        normalized = text.lower()
        words = re.findall(r"[a-z0-9][a-z0-9_-]*|[\u4e00-\u9fff]", normalized)
        features = words + [
            normalized[index:index + 3]
            for index in range(max(0, len(normalized) - 2))
            if not normalized[index:index + 3].isspace()
        ]
        vector = [0.0] * self.dimensions
        for feature in features:
            digest = hashlib.sha256(feature.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if not norm:
            return vector
        return [round(value / norm, 8) for value in vector]


def generate_embeddings(
    db: Session,
    chunks: list[KnowledgeChunk],
    force: bool = False,
    user_id: Optional[int] = None,
) -> list[KnowledgeEmbedding]:
    service = EmbeddingService()
    pending = []
    records = []
    for chunk in chunks:
        record = db.scalar(
            select(KnowledgeEmbedding).where(
                KnowledgeEmbedding.chunk_id == chunk.id
            )
        )
        if record and record.status == "READY" and not force:
            records.append(record)
            continue
        if record is None:
            record = KnowledgeEmbedding(
                chunk_id=chunk.id,
                embedding="[]",
                model=service.model,
                status="FAILED",
            )
            db.add(record)
        pending.append((chunk, record))

    if pending:
        try:
            input_texts = [chunk.content for chunk, _ in pending]
            vectors = tracked_ai_call(
                db,
                user_id=user_id,
                task_type="embedding",
                request_value=input_texts,
                model=service.model,
                operation=lambda: service.embed_texts(input_texts),
            )
            for (_, record), vector in zip(pending, vectors):
                record.embedding = json.dumps(vector)
                record.model = service.model
                record.status = "READY"
        except (AIServiceError, ValueError):
            for _, record in pending:
                record.embedding = "[]"
                record.model = service.model
                record.status = "FAILED"
        db.commit()
        records.extend(record for _, record in pending)
    return records
