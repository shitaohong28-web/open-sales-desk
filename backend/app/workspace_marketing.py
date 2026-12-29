"""Internal product marketing workspace. Status changes and their audits commit together."""

import json
from .time_utils import utc_now
from datetime import datetime
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .audit import parse_audit_json, record_audit
from .auth import require_permission, require_role
from .auth.dependencies import PERMISSION_PRODUCTS_READ
from .database import get_db
from .knowledge import shared
from .marketing_core import clean_fact
from .marketing_evidence import approved_rows, evidence
from .models import AuditLog, Product, ProductMarketingContent, User
from .product_marketing import (
    RESOURCE, STATUSES, _loads, conflict, content_values, draft, latest, lock,
    catalog_models, marketing_content_validator, new_version, other_model_in, retained_references,
)
from .schemas import ProductMarketingGenerateRequest

router = APIRouter(prefix="/api/workspace/marketing")
read = require_permission(PERMISSION_PRODUCTS_READ)
write = require_role("ADMIN", "SALES_MANAGER")
EDITABLE = {"DRAFT", "RETURNED", "APPROVED"}


class Generate(ProductMarketingGenerateRequest):
    model_config = ConfigDict(extra="forbid")
    product_id: int = Field(gt=0, strict=True)
    language: Literal["zh", "en"] = "en"
    expected_version: int = Field(ge=0, strict=True)


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(min_length=64, max_length=64)


class Edit(Revision):
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=50000)


class Review(Revision):
    decision: Literal["APPROVED", "RETURNED"]
    note: str = Field(default="", max_length=1000)


def identity(product: Product) -> dict:
    return {
        "id": product.id, "product_name": product.product_name or product.name,
        "sku": product.sku, "model_number": product.model_number,
    }


def revision(record: ProductMarketingContent, product: Product) -> str:
    data = [content_values(record), record.source_references, identity(product), product.updated_at]
    return sha256(json.dumps(data, default=str, sort_keys=True).encode()).hexdigest()


def state(record: ProductMarketingContent, metadata: dict, user: User, product: Product, models: set[str]) -> dict:
    status = record.status
    submitted = metadata.get("submitted_by")
    issue = claim_error(record, product, models) if status == "DRAFT" else None
    return {
        "submitted_by": submitted, "reviewed_by": metadata.get("reviewed_by"),
        "review_note": metadata.get("review_note", ""),
        "can_edit": status in EDITABLE,
        "can_submit": status == "DRAFT" and user.id == record.created_by and not issue,
        "submit_hint": (str(issue.detail) if issue else "请由当前版本的作者送审")
            if status == "DRAFT" and (issue or user.id != record.created_by) else "",
        "can_review": status == "REVIEWING" and bool(submitted and record.created_by)
        and user.id != record.created_by,
    }


def item(record, product, user, metadata, models, is_latest=True):
    values = content_values(record)
    values.update(identity(product))
    values.update(id=record.id, is_latest=is_latest, revision=revision(record, product))
    values.update(state(record, metadata, user, product, models))
    if not is_latest or user.role not in {"ADMIN", "SALES_MANAGER"}:
        values.update(can_edit=False, can_submit=False, can_review=False)
    return values


@router.get("")
def list_marketing(user: User = Depends(read), db: Session = Depends(get_db)):
    products = {p.id: p for p in db.scalars(select(Product).order_by(Product.id))}
    models = {p.model_number.strip() for p in products.values() if p.model_number.strip()}
    records = db.scalars(select(ProductMarketingContent).join(Product).order_by(
        ProductMarketingContent.updated_at.desc(), ProductMarketingContent.id.desc()
    )).all()
    metadata = {
        log.resource_id: parse_audit_json(log.after_data)
        for log in db.scalars(select(AuditLog).where(
            AuditLog.resource_type == RESOURCE,
            AuditLog.action.in_(["MARKETING_SUBMIT", "MARKETING_REVIEW"]),
        ).order_by(AuditLog.id))
    }
    latest_versions = {}
    for record in records:
        key = (record.product_id, record.content_type, record.language)
        latest_versions[key] = max(record.version, latest_versions.get(key, 0))
    stats = dict.fromkeys(STATUSES, 0)
    stats.update(total=len(records), latest=len(latest_versions))
    items = []
    for record in records:
        key = (record.product_id, record.content_type, record.language)
        current = record.version == latest_versions[key]
        if current and record.status in STATUSES:
            stats[record.status] += 1
        items.append(item(record, products[record.product_id], user, metadata.get(str(record.id), {}), models, current))
    return {
        "products": [identity(p) for p in products.values()], "items": items,
        "stats": stats, "can_write": user.role in {"ADMIN", "SALES_MANAGER"},
        "shared_enabled": shared.enabled(),
    }


def product_for(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id, populate_existing=True)
    if not product:
        raise HTTPException(404, "产品不存在")
    return product


def current(db, content_id, expected):
    record = db.get(ProductMarketingContent, content_id, populate_existing=True)
    if not record or not record.product_id:
        raise HTTPException(404, "营销内容不存在")
    product = product_for(db, record.product_id)
    head = latest(db, product.id, record.content_type, record.language)
    if head.id != record.id or expected != revision(record, product):
        raise conflict()
    return record, product


def save(db, user, product, record, action, before=None, **metadata):
    try:
        db.flush()
        snapshot = {
            "product_id": product.id, "version": record.version, "status": record.status,
            "revision": revision(record, product), **metadata,
        }
        record_audit(db, user, "MARKETING_" + action, RESOURCE, record.id, before, snapshot)
        result = item(record, product, user, metadata, catalog_models(db))
        db.commit()
        return result
    except IntegrityError as exc:
        db.rollback()
        raise conflict() from exc


@router.post("/generate")
def generate(payload: Generate, user: User = Depends(write), db: Session = Depends(get_db)):
    product = product_for(db, payload.product_id)
    model = clean_fact(product.model_number)
    rows = approved_rows(model)
    lock(db)
    product = product_for(db, payload.product_id)
    if model != clean_fact(product.model_number):
        raise conflict()
    previous = latest(db, product.id, payload.content_type, payload.language)
    version = previous.version if previous else 0
    if version != payload.expected_version or (previous and previous.status == "REVIEWING"):
        raise conflict()
    title, content, sources = draft(product, payload.content_type, payload.language, rows, catalog_models(db))
    record = new_version(
        db, product, payload.content_type, payload.language, user.id,
        title, content, sources, version + 1, "MOCK_AI",
    )
    return save(db, user, product, record, "GENERATE", previous_id=previous.id if previous else None)


@router.post("/{content_id}/versions")
def edit(content_id: int, payload: Edit, user: User = Depends(write), db: Session = Depends(get_db)):
    lock(db)
    original, product = current(db, content_id, payload.revision)
    if original.status not in EDITABLE:
        raise conflict()
    refs = retained_references(original, payload.title, payload.content)
    record = new_version(
        db, product, original.content_type, original.language, user.id,
        payload.title, payload.content, refs, original.version + 1, "MANUAL",
    )
    return save(db, user, product, record, "EDIT", previous_id=original.id)


def claim_error(record, product, models):
    text = f"{record.title}\n{record.content}"
    refs = _loads(record.source_references)
    if marketing_content_validator(product, record.title, record.content, refs):
        return HTTPException(422, "请先移除未经核实的商业声明")
    if not clean_fact(product.model_number) or not clean_fact(product.product_name or product.name):
        return HTTPException(422, "请先补齐产品名称和型号")
    for field in (product.model_number, product.product_name or product.name):
        if field.strip() not in text:
            return HTTPException(422, "请保留当前产品名称和型号")
    if not refs or not all(isinstance(ref, dict) and ref.get("value") for ref in refs):
        return HTTPException(422, "请重新生成有可追溯来源的版本")
    for ref in refs:
        if ref.get("type") == "PRODUCT_FIELD" and (
            ref.get("version") != product.updated_at.isoformat()
            or ref["value"] != clean_fact(getattr(product, ref.get("field", ""), None))
        ):
            return conflict()
    if other_model_in(text, product, models):
        return HTTPException(422, "请移除其他产品型号")
    return None


def verify_sources(db, content_id, expected):
    record, product = current(db, content_id, expected)
    error = claim_error(record, product, catalog_models(db))
    if error:
        raise error
    refs = _loads(record.source_references)
    if any(r.get("type") == "KNOWLEDGE_CHUNK" for r in refs):
        model = clean_fact(product.model_number)
        sources = evidence(approved_rows(model), model, record.language)
        if any(r != sources.get(r.get("field")) for r in refs if r.get("type") == "KNOWLEDGE_CHUNK"):
            raise conflict()
    lock(db)
    record, product = current(db, content_id, expected)
    if other_model_in(f"{record.title}\n{record.content}", product, catalog_models(db)):
        raise conflict()
    return record, product


@router.post("/{content_id}/submit")
def submit(content_id: int, payload: Revision, user: User = Depends(write), db: Session = Depends(get_db)):
    record, product = current(db, content_id, payload.revision)
    if record.status != "DRAFT" or not record.created_by:
        raise conflict()
    if user.id != record.created_by:
        raise HTTPException(403, "请由当前版本的作者送审")
    record, product = verify_sources(db, content_id, payload.revision)
    record.status = "REVIEWING"
    record.updated_by = user.id
    record.updated_at = utc_now()
    return save(db, user, product, record, "SUBMIT", {"status": "DRAFT"}, submitted_by=user.id)


@router.post("/{content_id}/review")
def review(content_id: int, payload: Review, user: User = Depends(write), db: Session = Depends(get_db)):
    if payload.decision == "RETURNED" and not payload.note:
        raise HTTPException(422, "请填写退回原因")
    if payload.decision == "APPROVED":
        record, product = verify_sources(db, content_id, payload.revision)
    else:
        lock(db)
        record, product = current(db, content_id, payload.revision)
    if record.status != "REVIEWING":
        raise conflict()
    submitted = db.scalar(select(AuditLog).where(
        AuditLog.resource_type == RESOURCE, AuditLog.resource_id == str(record.id),
        AuditLog.action == "MARKETING_SUBMIT",
    ).order_by(AuditLog.id.desc()).limit(1))
    if not submitted or not record.created_by or not submitted.user_id or submitted.user_id != record.updated_by:
        raise conflict()
    if user.id == record.created_by or (payload.decision == "APPROVED" and user.id == submitted.user_id):
        raise HTTPException(403, "作者和送审人不能审核本版本")
    record.status = payload.decision
    record.updated_by = user.id
    record.updated_at = utc_now()
    return save(
        db, user, product, record, "REVIEW", {"status": "REVIEWING"},
        submitted_by=submitted.user_id, reviewed_by=user.id, review_note=payload.note,
    )
