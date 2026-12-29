"""Synchronous local worker with durable SQLite job state.

The worker is intentionally explicit: no background thread is started during
FastAPI startup, avoiding duplicate workers under uvicorn reload/multi-process.
Each execution claims a pending job before running its whitelisted handler.
"""

from __future__ import annotations

import json
from ..time_utils import utc_now
from datetime import datetime
from typing import Any, Callable, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..ai import InquiryAnalyzer
from ..knowledge.embedding import generate_embeddings
from ..inquiry_progress import advance_preparation
from ..inquiry_context import inquiry_input
from ..models import FollowUpTask, Inquiry, KnowledgeChunk, TaskJob
from ..ai.usage import tracked_ai_call


TASK_TYPES = {
    "EMAIL_SYNC",
    "AI_ANALYSIS",
    "EMBEDDING_BUILD",
    "FOLLOW_UP_CHECK",
}
TASK_STATUSES = {"PENDING", "RUNNING", "SUCCESS", "FAILED"}
EmailHandler = Callable[[Session, dict[str, Any]], dict[str, Any]]


class TaskExecutionError(RuntimeError):
    pass


def parse_task_json(value: str) -> dict[str, Any]:
    try:
        parsed = json.loads(value or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def task_job_out_values(job: TaskJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "task_type": job.task_type,
        "status": job.status,
        "payload": parse_task_json(job.payload),
        "retry_count": job.retry_count,
        "error_message": job.error_message,
        "scheduled_at": job.scheduled_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "result": parse_task_json(job.result),
        "created_at": job.created_at,
    }


def enqueue_task(
    db: Session,
    task_type: str,
    payload: Optional[dict[str, Any]] = None,
    scheduled_at: Optional[datetime] = None,
    *,
    deduplicate: bool = True,
    completed_result: Optional[dict[str, Any]] = None,
) -> TaskJob:
    normalized_type = task_type.strip().upper()
    if normalized_type not in TASK_TYPES:
        raise ValueError("Unsupported task type.")
    payload_json = _canonical_json(payload or {})
    if deduplicate and completed_result is None:
        existing = db.scalar(
            select(TaskJob)
            .where(
                TaskJob.task_type == normalized_type,
                TaskJob.payload == payload_json,
                TaskJob.status.in_(["PENDING", "RUNNING"]),
            )
            .order_by(TaskJob.id.desc())
            .limit(1)
        )
        if existing is not None:
            return existing
    now = utc_now()
    job = TaskJob(
        task_type=normalized_type,
        status="SUCCESS" if completed_result is not None else "PENDING",
        payload=payload_json,
        scheduled_at=scheduled_at or now,
        started_at=now if completed_result is not None else None,
        finished_at=now if completed_result is not None else None,
        result=_canonical_json(completed_result or {}),
    )
    db.add(job)
    db.flush()
    return job


def _require_positive_id(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool):
        raise TaskExecutionError(f"{key} must be a positive integer.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise TaskExecutionError(f"{key} must be a positive integer.") from exc
    if parsed <= 0:
        raise TaskExecutionError(f"{key} must be a positive integer.")
    return parsed


def _execute_ai_analysis(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    inquiry_id = _require_positive_id(payload, "inquiry_id")
    inquiry = db.get(Inquiry, inquiry_id)
    if inquiry is None:
        raise TaskExecutionError("Inquiry not found.")
    text = inquiry_input(db, inquiry, inquiry.content)
    analysis = tracked_ai_call(
        db,
        user_id=inquiry.owner_id,
        task_type="inquiry_analysis",
        request_value=text,
        operation=lambda: InquiryAnalyzer().analyze(text),
    )
    inquiry.analysis_result = json.dumps(analysis, ensure_ascii=False)
    advance_preparation(db, inquiry, "ANALYZED")
    return {"inquiry_id": inquiry.id, "analysis": analysis}


def _execute_embedding_build(
    db: Session,
    payload: dict[str, Any],
) -> dict[str, Any]:
    document_id = _require_positive_id(payload, "document_id")
    chunks = list(
        db.scalars(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == document_id)
            .order_by(KnowledgeChunk.chunk_index)
        ).all()
    )
    if not chunks:
        raise TaskExecutionError("Knowledge document has no chunks.")
    records = generate_embeddings(db, chunks, force=True)
    failed_count = sum(record.status != "READY" for record in records)
    if failed_count:
        # generate_embeddings intentionally persists FAILED records so they can
        # be inspected. Surface that outcome to the task engine instead of
        # incorrectly marking the build job SUCCESS.
        raise TaskExecutionError(
            f"{failed_count} knowledge embedding(s) failed."
        )
    return {
        "document_id": document_id,
        "embedding_count": len(records),
    }


def _execute_follow_up_check(
    db: Session,
    payload: dict[str, Any],
) -> dict[str, Any]:
    now = utc_now()
    tasks = list(
        db.scalars(
            select(FollowUpTask).where(
                FollowUpTask.status == "PENDING",
                FollowUpTask.due_date < now,
            )
        ).all()
    )
    for task in tasks:
        task.status = "OVERDUE"
    return {"checked_at": now.isoformat(), "overdue_marked": len(tasks)}


def _dispatch(
    db: Session,
    job: TaskJob,
    email_handler: Optional[EmailHandler],
) -> dict[str, Any]:
    payload = parse_task_json(job.payload)
    if job.task_type == "AI_ANALYSIS":
        return _execute_ai_analysis(db, payload)
    if job.task_type == "EMBEDDING_BUILD":
        return _execute_embedding_build(db, payload)
    if job.task_type == "FOLLOW_UP_CHECK":
        return _execute_follow_up_check(db, payload)
    if job.task_type == "EMAIL_SYNC":
        import os
        if os.getenv("SALES_EMPTY_START") == "1":
            raise TaskExecutionError("Legacy mail imports are disabled.")
        if email_handler is None:
            raise TaskExecutionError("EMAIL_SYNC handler is unavailable.")
        return email_handler(db, payload)
    raise TaskExecutionError("Unsupported task type.")


def execute_task(
    db: Session,
    job: TaskJob,
    email_handler: Optional[EmailHandler] = None,
) -> TaskJob:
    job_id = job.id
    now = utc_now()
    claimed = db.execute(
        update(TaskJob)
        .where(TaskJob.id == job_id, TaskJob.status == "PENDING")
        .values(status="RUNNING", started_at=now, finished_at=None)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        db.expire_all()
        raise TaskExecutionError("Task was already claimed by another worker.")
    db.commit()
    db.expire_all()
    job = db.get(TaskJob, job_id)
    try:
        result = _dispatch(db, job, email_handler)
        if not isinstance(result, dict):
            raise TaskExecutionError("Task handler must return a JSON object.")
        db.flush()
        job = db.get(TaskJob, job_id)
        job.status = "SUCCESS"
        job.result = _canonical_json(result)
        job.error_message = ""
        job.finished_at = utc_now()
        db.commit()
    except Exception as exc:
        db.rollback()
        job = db.get(TaskJob, job_id)
        job.status = "FAILED"
        job.retry_count = (job.retry_count or 0) + 1
        job.error_message = f"{type(exc).__name__}: {exc}"[:2_000]
        job.finished_at = utc_now()
        db.commit()
    db.refresh(job)
    return job


def retry_task(
    db: Session,
    job: TaskJob,
    scheduled_at: Optional[datetime] = None,
) -> TaskJob:
    job_id = job.id
    retried = db.execute(
        update(TaskJob)
        .where(TaskJob.id == job_id, TaskJob.status == "FAILED")
        .values(
            status="PENDING",
            scheduled_at=scheduled_at or utc_now(),
            started_at=None,
            finished_at=None,
            error_message="",
            result="{}",
        )
        .execution_options(synchronize_session=False)
    )
    if retried.rowcount != 1:
        db.rollback()
        db.expire_all()
        raise TaskExecutionError("Only FAILED jobs can be retried.")
    db.commit()
    db.expire_all()
    return db.get(TaskJob, job_id)


def run_pending_tasks(
    db: Session,
    limit: int = 20,
    email_handler: Optional[EmailHandler] = None,
) -> list[TaskJob]:
    now = utc_now()
    jobs = list(
        db.scalars(
            select(TaskJob)
            .where(
                TaskJob.status == "PENDING",
                TaskJob.scheduled_at <= now,
            )
            .order_by(TaskJob.scheduled_at, TaskJob.id)
            .limit(limit)
        ).all()
    )
    results = []
    for job in jobs:
        try:
            results.append(execute_task(db, job, email_handler))
        except TaskExecutionError:
            db.rollback()
    return results
