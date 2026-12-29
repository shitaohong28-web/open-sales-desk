"""Offline knowledge policy for the standalone edition."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..models import KnowledgeChunk, KnowledgeDocument


def enabled() -> bool:
    return False


def retrieve(query, limit=5, category=None):
    raise HTTPException(503, "此版本仅使用本地知识库")


def active_chunks():
    return (
        select(KnowledgeChunk)
        .join(KnowledgeChunk.document)
        .options(joinedload(KnowledgeChunk.document))
        .where(
            KnowledgeChunk.is_active.is_(True),
            KnowledgeDocument.is_active.is_(True),
            KnowledgeDocument.is_deleted.is_(False),
            KnowledgeDocument.processing_status == "PROCESSED",
        )
    )


def validate_sources(db: Session, sources: list[dict]) -> list[dict]:
    """Keep the exact citation snapshot only if its original local chunk is still usable."""
    if not sources:
        return sources
    if any(type(source.get("chunk_id")) is not int for source in sources):
        raise HTTPException(409, "引用编号无效，请重新检索")
    ids = {source["chunk_id"] for source in sources}
    rows = db.scalars(active_chunks().where(KnowledgeChunk.id.in_(ids))).all()
    chunks = {chunk.id: chunk for chunk in rows}
    for source in sources:
        chunk = chunks.get(source["chunk_id"])
        if (
            not chunk
            or source.get("provenance") is not None
            or source.get("content") != chunk.content
            or source.get("document_name") != chunk.document.name
            or source.get("category") != chunk.category
            or source.get("importance") != chunk.importance
        ):
            raise HTTPException(409, "引用资料已停用、变更或不可用，请重新检索并更新草稿")
    return sources
