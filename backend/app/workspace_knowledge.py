"""Local knowledge search with the existing workspace response contract."""
from collections import Counter, defaultdict
from hashlib import sha256
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth.dependencies import (
    PERMISSION_KNOWLEDGE_READ,
    PERMISSION_KNOWLEDGE_SEARCH,
    require_permission,
)
from .database import get_db
from .knowledge import search_documents
from .knowledge.shared import active_chunks
from .models import KnowledgeChunk, KnowledgeDocument

router = APIRouter(prefix="/api/workspace/knowledge")


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, strict=True, ge=1, le=20)
    category: Optional[str] = Field(default=None, min_length=1, max_length=30)


def _counts(documents: int, active: int, chunks: int) -> dict:
    return {
        "documents": documents,
        "chunks": chunks,
        "statuses": {
            "approved": active,
            "source_verified": 0,
            "pending_review": documents - active,
        },
    }


@router.get("/overview", dependencies=[Depends(require_permission(PERMISSION_KNOWLEDGE_READ))])
def overview(db: Session = Depends(get_db)):
    documents = set(db.scalars(select(KnowledgeDocument.id).where(
        KnowledgeDocument.is_deleted.is_(False)
    )))
    # Only count fragments available to search. A document can span multiple categories.
    chunks = db.scalars(active_chunks()).all()
    by_category = defaultdict(set)
    counts = Counter()
    for chunk in chunks:
        by_category[chunk.category].add(chunk.document_id)
        counts[chunk.category] += 1
    active = {chunk.document_id for chunk in chunks}
    categories = [
        {"category": name, **_counts(len(ids), len(ids), counts[name])}
        for name, ids in sorted(by_category.items())
    ]
    return {**_counts(len(documents), len(active), len(chunks)), "categories": categories}


@router.post("/search", dependencies=[Depends(require_permission(PERMISSION_KNOWLEDGE_SEARCH))])
def search(payload: SearchRequest, db: Session = Depends(get_db)):
    statement = active_chunks()
    if payload.category:
        statement = statement.where(KnowledgeChunk.category == payload.category)
    chunks = {chunk.id: chunk for chunk in db.scalars(statement)}
    matches = search_documents(chunks.values(), payload.query, limit=payload.limit, mode="keyword")
    results = []
    for match in matches:
        chunk = chunks[match["chunk_id"]]
        results.append({
            "document_name": chunk.document.name,
            "category": chunk.category,
            "content": chunk.content,
            "score": match["score"],
            "status": "active",
            "provenance": {
                "shared_document_id": chunk.document_id,
                "shared_chunk_id": chunk.id,
                "source_sha256": sha256(chunk.document.content.encode()).hexdigest(),
                "content_sha256": sha256(chunk.content.encode()).hexdigest(),
            },
        })
    return {"scope": "active", "results": results}
