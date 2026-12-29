"""Transaction-safe Mock AI usage estimation and recording."""

from __future__ import annotations

import json
import math
from time import perf_counter
from typing import Any, Callable, TypeVar

from sqlalchemy.orm import Session

from ..models import AIUsageLog
from . import budget, settings
from ..logging import get_correlation_id, get_logger

T = TypeVar("T")
TASK_TYPES = {
    "inquiry_analysis",
    "reply_generation",
    "embedding",
    "knowledge_search",
    "other",
}
MOCK_MODELS = {
    "inquiry_analysis": "mock-inquiry-v1",
    "reply_generation": "mock-reply-v1",
    "embedding": "mock-hash-embedding-v1",
    "knowledge_search": "mock-hybrid-search-v1",
    "other": "mock-generic-v1",
}
# Hypothetical USD rates per million tokens, used only for budget estimation.
MOCK_INPUT_RATE = 0
MOCK_OUTPUT_RATE = 0
logger = get_logger("app.ai_usage")


def estimate_tokens(value: Any) -> int:
    if value is None:
        return 0
    text = value if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, default=str, sort_keys=True
    )
    return max(1, math.ceil(len(text.encode("utf-8")) / 4)) if text else 0


def calculate_estimated_cost(request_tokens: int, response_tokens: int) -> float:
    return round(
        request_tokens / 1_000_000 * MOCK_INPUT_RATE
        + response_tokens / 1_000_000 * MOCK_OUTPUT_RATE,
        8,
    )


@settings.call_scope()
def tracked_ai_call(
    db: Session,
    *,
    user_id: int | None,
    task_type: str,
    request_value: Any,
    operation: Callable[[], T],
    provider: str = "MOCK",
    model: str | None = None,
) -> T:
    normalized_task = task_type if task_type in TASK_TYPES else "other"
    request_tokens = estimate_tokens(request_value)
    if not model and normalized_task in ("inquiry_analysis", "reply_generation") and not budget.mock():
        provider, model = "OPENAI", settings.current().model
    log = AIUsageLog(
        user_id=user_id,
        provider=provider,
        model=model or MOCK_MODELS[normalized_task],
        task_type=normalized_task,
        request_tokens=request_tokens,
        response_tokens=0,
        total_tokens=request_tokens,
        estimated_cost=calculate_estimated_cost(request_tokens, 0),
        duration_ms=0,
        status="FAILED",
        error_message="IN_PROGRESS",
    )
    db.add(log)
    db.flush()
    started = perf_counter()
    try:
        result = operation()
        response_tokens = estimate_tokens(result)
        log.response_tokens = response_tokens
        log.total_tokens = request_tokens + response_tokens
        log.estimated_cost = calculate_estimated_cost(request_tokens, response_tokens)
        log.duration_ms = max(0, round((perf_counter() - started) * 1000))
        log.status = "SUCCESS"
        log.error_message = ""
        db.commit()
        logger.info("ai_call_completed", extra={"fields": {
            "request_id": get_correlation_id(),
            "usage_log_id": log.id,
            "task_type": normalized_task,
            "provider": provider,
            "model": log.model,
            "status": log.status,
            "total_tokens": log.total_tokens,
            "estimated_cost": float(log.estimated_cost),
            "duration_ms": log.duration_ms,
        }})
        return result
    except Exception as exc:
        log.duration_ms = max(0, round((perf_counter() - started) * 1000))
        log.status = "FAILED"
        log.error_message = f"{type(exc).__name__}: {exc}"[:2000]
        db.commit()
        logger.error("ai_call_failed", extra={"fields": {
            "request_id": get_correlation_id(),
            "usage_log_id": log.id,
            "task_type": normalized_task,
            "provider": provider,
            "model": log.model,
            "status": log.status,
            "duration_ms": log.duration_ms,
            "error_type": type(exc).__name__,
        }})
        raise
