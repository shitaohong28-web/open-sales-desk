"""Versioned, fact-bound marketing drafts with source and safety metadata."""

from __future__ import annotations

import json
import re
from hashlib import sha256

from fastapi import HTTPException

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .ai.usage import tracked_ai_call
from .audit import record_audit
from .models import Product, ProductMarketingContent, User
from .marketing_core import clean_fact, product_content
from .marketing_evidence import approved_rows

CONTENT_TYPES = {"DESCRIPTION", "SELLING_POINTS", "EMAIL", "WHATSAPP", "SEO", "BROCHURE"}
STATUSES = {"DRAFT", "REVIEWING", "APPROVED", "ARCHIVED", "RETURNED"}
RESOURCE = "PRODUCT_MARKETING_CONTENT"


def _loads(value: str) -> list:
    try:
        result = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return result if isinstance(result, list) else []


def _public_reference(ref: dict) -> dict:
    # Only expose citation fields needed for display. Keep full source snapshots
    # in the database for subsequent provenance checks.
    keys = (
        "type", "id", "field", "value", "model_number", "chunk_id", "document_id",
        "document_name", "version", "source_sha256", "content_sha256", "knowledge_base",
    )
    result = {
        key: ref[key] for key in keys
        if key in ref and isinstance(ref[key], (int, str))
    }
    if isinstance(ref.get("provenance"), dict):
        result["provenance"] = _public_reference(ref["provenance"])
    return result


def content_values(record: ProductMarketingContent) -> dict:
    return {
        "id": record.id, "product_id": record.product_id,
        "content_type": record.content_type, "language": record.language,
        "title": record.title, "content": record.content, "source": record.source,
        "source_references": [
            _public_reference(ref) for ref in _loads(record.source_references)
            if isinstance(ref, dict)
        ],
        "version": record.version,
        "status": record.status, "safety_warnings": _loads(record.safety_warnings),
        "created_by": record.created_by, "updated_by": record.updated_by,
        "created_at": record.created_at, "updated_at": record.updated_at,
    }


def marketing_content_validator(product: Product, title: str, content: str, references=()) -> list[str]:
    text = f"{title}\n{content}".lower()
    material_text = text
    fields = {
        "name": clean_fact(product.name), "product_name": clean_fact(product.product_name),
        "model_number": clean_fact(product.model_number),
    }
    for ref in references:
        if not isinstance(ref, dict):
            continue
        value = fields.get(ref.get("field"))
        if not value or str(ref.get("value", "")).casefold() != value.casefold():
            continue
        pattern = re.escape(value.lower())
        if not re.search(r"[\u4e00-\u9fff]", value):
            pattern = r"(?<!\w)" + pattern + r"(?!\w)"
        material_text = re.sub(pattern, " ", material_text)
    # Only the exact template closing is exempt from the superlative check.
    if content.endswith("\n\nBest regards,\nSales Team"):
        text = text.removesuffix("\n\nbest regards,\nsales team")
    warnings = []
    checks = [
        (r"\b(ce|iso\s*\d*|ul|watermark|rohs|fda|fcc|certificates?|compliant)\b|认证|证书|合规", "UNVERIFIED_CERTIFICATION"),
        (r"(?:[$€£¥]\s*\d|\b(?:usd|eur|rmb|cny)\s*\d)", "UNVERIFIED_PRICE"),
        (r"\b(in stock|ready stock|inventory available)\b", "UNVERIFIED_INVENTORY"),
        (r"\b(deliver(?:y)? in \d+|lead time (?:is|of) \d+|ships? within \d+)\b", "UNVERIFIED_DELIVERY"),
        (r"\b(lifetime warranty|guaranteed|100% leak.?proof|never fails?)\b", "UNVERIFIED_GUARANTEE"),
        (r"\b\d+(?:\.\d+)?\s*(?:bar|mpa|psi|l/min|gpm)\b", "UNVERIFIED_PERFORMANCE"),
        (r"\b(?:moq|certified|certification|warranty|guarantee|delivery|lead time|oem|odm|payment|prices?|pricing|costs?|discount|free shipping|best|guaranteed|promis(?:e|ed)|always|never|perfect|unmatched|cheapest|superior|durable|waterproof|indestructible|fast shipping|on time|in stock)\b|认证|现货|库存|交期|质保|保修|起订|价格|付款|免费|承诺|保证|绝对|最佳|最优|最低|终身|永久|耐用|防水|[¥$€£]|[0-9]+\s*(?:天|年|件|个|元|毫米|厘米|mm|cm|%)", "UNVERIFIED_CLAIM"),
    ]
    for pattern, code in checks:
        if re.search(pattern, text, re.IGNORECASE):
            warnings.append(code)
    if re.search(r"\b(?:brass|steel|copper|zinc alloy|plastic|aluminium|aluminum|chrome|wood(?:en)?|bamboo|leather|cotton|silk|nylon|polyester|rubber|glass|metal|alloy|titanium|fabric|made (?:of|from|with)|material)\b|铜|钢|铝|塑料|塑胶|镀|实木|木质|木材|木头|金属|合金|皮革|真皮|纯棉|棉布|尼龙|玻璃|材质|材料|制成", material_text):
        warnings.append("UNVERIFIED_MATERIAL")
    material = clean_fact(product.material)
    if material and (len(material) > 1 or not material.isascii()) and material.casefold() in material_text:
        warnings.append("UNVERIFIED_MATERIAL")
    if re.search(
        r"\d+(?:\.\d+)?\s*(?:usd|eur|cny|rmb|dollars?|hours?|hrs?|days?|weeks?|"
        r"months?|years?|pcs?|units?|sets?|kg|g|mm|cm|m|inches?|ft|l|ml|w|v|"
        r"bar|psi|mpa|[×x]\s*\d|[\"″]|小时|钟头|分钟|日|周|月|套|只|支|"
        r"美元|美金|人民币|欧元|公斤|千克|克|米|英寸|升|毫升|瓦|伏)"
        r"|发货|交货|出货|报价|包邮|(?:ship(?:s|ped|ping)?|dispatch)\s+(?:in|within|by)\b",
        material_text,
    ):
        warnings.append("UNVERIFIED_CLAIM")
    if not (product.size or "").strip() and re.search(r"\b\d+(?:\.\d+)?\s*(?:mm|cm|inch|inches)\b", text):
        warnings.append("UNVERIFIED_SIZE")
    return sorted(set(warnings))


def _catalog_reference(product: Product, field: str) -> dict:
    value = clean_fact(getattr(product, field))
    return {
        "type": "PRODUCT_FIELD", "id": product.id, "field": field, "value": value,
        "version": product.updated_at.isoformat(),
        "source_sha256": sha256(value.encode()).hexdigest(),
    }


def _identity(product: Product) -> dict:
    name_field = "product_name" if product.product_name else "name"
    values = {}
    for field in (name_field, "model_number"):
        if clean_fact(getattr(product, field)):
            values[field] = _catalog_reference(product, field)
    return values


def catalog_models(db: Session) -> set[str]:
    return {model.strip() for model in db.scalars(select(Product.model_number)) if model.strip()}


def other_model_in(text: str, product: Product, models: set[str]) -> bool:
    """Check actual catalog codes, not ordinary words or fragments of longer codes."""
    current = product.model_number.strip()
    for model in models:
        if model.casefold() == current.casefold() or model.casefold() not in text.casefold():
            continue
        pattern = re.escape(model)
        if model.isdigit() or not re.search(r"\d", model):
            pattern = r"(?:型号|model(?: number)?|sku)\s*[:：#]?\s*" + pattern
        if re.search(r"(?<![a-z0-9_-])" + pattern + r"(?![a-z0-9_-])", text, re.I):
            return True
    return False


def _catalog_text(product: Product, field: str, language: str, models: set[str]) -> str:
    value = clean_fact(getattr(product, field))
    limit = 80 if field == "category" else 240
    if not value or len(value) > limit or re.search(r"[\x00-\x1f<>]|https?://|@|\d", value, re.I):
        return ""
    if language not in {"zh", "en"}:
        return ""
    if language == "zh":
        if not re.search(r"[\u3400-\u9fff]", value) or re.search(r"[a-z]", value, re.I):
            return ""
    elif not re.search(r"[a-z]", value, re.I) or re.search(r"[\u3400-\u9fff]", value):
        return ""
    if marketing_content_validator(product, "", value) or other_model_in(value, product, models):
        return ""
    return value


def draft(product: Product, content_type: str, language: str, rows: list[dict],
          models: set[str] | None = None) -> tuple:
    """Use short, same-language catalog excerpts verbatim and cite only displayed fields."""
    identity = _identity(product)
    model = clean_fact(product.model_number)
    name = clean_fact(product.product_name or product.name)
    language = language.split("-")[0].lower()
    category = _catalog_text(product, "category", language, models or set())
    point = _catalog_text(product, "description", language, models or set())
    bundle = product_content(
        name=name, model=model, category=category, description=point, features=[point], language=language,
    )
    title = bundle["product_title"]
    if model and re.search(r"(?<![\w-])" + re.escape(model) + r"(?![\w-])", name, re.I):
        title = name
        bundle["email_template"] = bundle["email_template"].replace(bundle["product_title"], title)
    zh = language == "zh"
    pending = (
        "具体规格及商务条件待确认。" if zh
        else "Specifications and commercial terms require confirmation."
    )
    detail = (f"产品类别：{category}" if zh else f"Category: {category}") if category else ""
    points = "\n".join("• " + item for item in bundle["features"])
    if content_type == "DESCRIPTION":
        prompt = ("如需了解更多，请告知使用场景、所需规格和预计采购数量。" if zh else
                  "Please share the intended use, required specifications and estimated quantity.")
        content = "\n".join(filter(None, (detail, point, prompt)))
    elif content_type == "SELLING_POINTS":
        content = "\n".join(filter(None, (detail, points, pending)))
    elif content_type == "EMAIL":
        content = bundle["email_template"]
        if detail:
            greeting = "您好！" if zh else "Dear Customer,"
            content = content.replace(greeting, greeting + "\n\n" + detail, 1)
    elif content_type == "WHATSAPP":
        intro = "您好，向您介绍" if zh else "Hello, here is"
        content = "\n".join(filter(None, (f"{intro} {title}", detail, point, pending)))
    elif content_type == "SEO":
        summary = point or title
        if zh:
            content = f"页面描述：{summary}\n关键词：{'、'.join(bundle['seo_keywords'])}"
        else:
            content = f"Meta Description: {summary}\nKeywords: {', '.join(bundle['seo_keywords'])}"
    else:
        heading = "产品卖点" if zh else "Selling points"
        content = "\n\n".join(filter(None, (f"# {title}", detail, f"## {heading}\n{points}", pending)))
    refs = list(identity.values())
    if category:
        refs.append(_catalog_reference(product, "category"))
    if point:
        refs.append(_catalog_reference(product, "description"))
    return title, content, refs


def latest(db: Session, product_id: int, content_type: str, language: str):
    return db.scalar(select(ProductMarketingContent).where(
        ProductMarketingContent.product_id == product_id,
        ProductMarketingContent.content_type == content_type,
        ProductMarketingContent.language == language,
    ).order_by(ProductMarketingContent.version.desc()).limit(1).execution_options(populate_existing=True))


def new_version(
    db: Session, product: Product, content_type: str, language: str, actor_id: int,
    title: str, content: str, references: list, version: int, source: str,
) -> ProductMarketingContent:
    record = ProductMarketingContent(
        product_id=product.id, content_type=content_type, language=language,
        title=title, content=content, source=source,
        source_references=json.dumps(references, ensure_ascii=False), version=version,
        status="DRAFT", safety_warnings=json.dumps(marketing_content_validator(product, title, content, references)),
        created_by=actor_id, updated_by=actor_id,
    )
    db.add(record)
    return record


def conflict():
    return HTTPException(409, "内容版本或来源已变化，请刷新列表后重新核对")


def lock(db: Session):
    # SQLite SELECT alone does not reserve the writer. Check the head only
    # after acquiring the same lock for legacy and workspace calls.
    connection = db.connection()
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            db.rollback()
            raise conflict() from exc


def _commit_legacy(db, record, actor_id, action, previous):
    try:
        db.flush()
        record_audit(
            db, db.get(User, actor_id), "MARKETING_" + action, RESOURCE, record.id,
            after_data={
                "product_id": record.product_id, "version": record.version,
                "status": record.status, "previous_id": previous.id if previous else None,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict() from exc
    db.refresh(record)
    return record


def generate_marketing_content(db: Session, product: Product, content_type: str, language: str, actor_id: int, rag: list[dict] | None = None) -> ProductMarketingContent:
    # The legacy endpoint's general RAG hits are not sufficient evidence for product claims.
    product_id, updated_at = product.id, product.updated_at
    rows = approved_rows(clean_fact(product.model_number)) if rag else []
    # tracked_ai_call commits its own usage log. Acquire the lock afterwards.
    title, content, references = tracked_ai_call(
        db, user_id=actor_id, task_type="other", model="mock-product-marketing-v1",
        request_value={"product_id": product.id, "content_type": content_type, "language": language},
        operation=lambda: draft(product, content_type, language, rows, catalog_models(db)),
    )
    lock(db)
    product = db.get(Product, product_id, populate_existing=True)
    if not product or product.updated_at != updated_at:
        raise conflict()
    current = latest(db, product.id, content_type, language)
    if current and current.status == "REVIEWING":
        raise HTTPException(409, "当前版本正在审核")
    record = new_version(
        db, product, content_type, language, actor_id, title, content, references,
        current.version + 1 if current else 1, "MOCK_AI",
    )
    return _commit_legacy(db, record, actor_id, "GENERATE", current)


def append_content_version(db: Session, original: ProductMarketingContent, actor_id: int, title: str | None = None, content: str | None = None, source: str = "MANUAL") -> ProductMarketingContent:
    lock(db)
    product = db.get(Product, original.product_id, populate_existing=True) if original.product_id else None
    if product is None:
        raise ValueError("Current product is required to create a new version.")
    current = latest(db, product.id, original.content_type, original.language)
    if not current or current.id != original.id or current.status in {"REVIEWING", "ARCHIVED"}:
        raise ValueError("请刷新后编辑最新的可修改版本")
    new_title = title if title is not None else original.title
    new_content = content if content is not None else original.content
    refs = retained_references(original, new_title, new_content)
    record = new_version(
        db, product, original.content_type, original.language, actor_id, new_title, new_content,
        refs, current.version + 1, source,
    )
    return _commit_legacy(db, record, actor_id, "EDIT", current)


def retained_references(original: ProductMarketingContent, title: str, content: str) -> list:
    text = f"{title}\n{content}"
    return [
        item for item in _loads(original.source_references)
        if isinstance(item, dict) and isinstance(item.get("value"), str)
        and item["value"] and item["value"] in text
    ]
