"""Transactional sales event helpers; callers own the commit boundary."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .models import PipelineStageHistory, SalesPipeline, User


def log_pipeline_change(
    db: Session, pipeline: SalesPipeline, actor: User, old_stage: str,
    new_stage: str, reason: str = "",
) -> PipelineStageHistory:
    record = PipelineStageHistory(
        pipeline_id=pipeline.id, old_stage=old_stage, new_stage=new_stage,
        changed_by=actor.id, change_reason=reason.strip()[:2000],
    )
    db.add(record)
    return record
