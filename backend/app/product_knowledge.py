"""Fact-bound Mock product knowledge, completeness, FAQ, and audit helpers."""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .models import (
    KnowledgeChunk, KnowledgeDocument, Product, ProductFAQ,
    ProductKnowledgeAudit, ProductKnowledgeProfile,
)

FAQ_CATEGORIES = {"PRODUCT", "OEM", "QUALITY", "SHIPPING", "PAYMENT", "GENERAL"}
FAQ_SOURCES = {"MANUAL", "KNOWLEDGE_BASE", "MOCK_AI"}
FACT_FIELDS = (
    "product_name", "model_number", "category", "material", "size",
    "surface_finish", "moq", "oem_odm",
)


def _loads(value: str, fallback):
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError):
        return fallback
    return parsed if isinstance(parsed, type(fallback)) else fallback


def profile_values(profile: ProductKnowledgeProfile | None) -> dict:
    if profile is None:
        return {}
    return {
        "id": profile.id, "product_id": profile.product_id, "summary": profile.summary,
        "selling_points": _loads(profile.selling_points, []),
        "applications": _loads(profile.applications, []),
        "target_markets": _loads(profile.target_markets, []),
        "customer_types": _loads(profile.customer_types, []),
        "sales_notes": profile.sales_notes, "faq_count": profile.faq_count,
        "completeness_score": profile.completeness_score,
        "source_references": _loads(profile.source_references, []),
        "created_at": profile.created_at, "updated_at": profile.updated_at,
    }


def calculate_product_completeness(db: Session, product: Product) -> dict:
    present = sum(bool(str(getattr(product, field, "") or "").strip()) for field in FACT_FIELDS)
    field_score = present / len(FACT_FIELDS) * 25
    description_score = 25 if (product.description or "").strip() else 0
    image_score = 25 if (product.image_url or "").strip() else 0
    profile = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product.id))
    faq_count = db.scalar(select(func.count(ProductFAQ.id)).where(ProductFAQ.product_id == product.id)) or 0
    has_knowledge = bool(profile and (
        profile.summary.strip() or _loads(profile.selling_points, []) or
        _loads(profile.applications, []) or profile.source_references != "[]"
    )) or faq_count > 0
    score = round(field_score + description_score + image_score + (25 if has_knowledge else 0), 2)
    return {
        "product_id": product.id, "product_name": product.product_name or product.name,
        "model_number": product.model_number, "score": score,
        "missing_fields": [field for field in FACT_FIELDS if not str(getattr(product, field, "") or "").strip()],
        "faq_count": faq_count, "has_product_knowledge": has_knowledge,
    }


def refresh_profile_stats(db: Session, product_id: int) -> None:
    profile = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product_id))
    product = db.get(Product, product_id)
    if profile and product:
        values = calculate_product_completeness(db, product)
        profile.faq_count = values["faq_count"]
        profile.completeness_score = values["score"]


def _relevant_chunks(db: Session, product: Product, limit: int = 5) -> list[KnowledgeChunk]:
    terms = [value.strip() for value in (product.product_name, product.model_number, product.category) if value and value.strip()]
    if not terms:
        return []
    conditions = [KnowledgeChunk.content.ilike(f"%{term}%") for term in terms]
    return list(db.scalars(
        select(KnowledgeChunk).join(KnowledgeDocument).where(
            KnowledgeChunk.is_active.is_(True), KnowledgeDocument.is_active.is_(True),
            KnowledgeDocument.is_deleted.is_(False),
            or_(*conditions),
        ).order_by(KnowledgeChunk.importance.desc(), KnowledgeChunk.id).limit(limit)
    ).all())


def generate_product_profile(db: Session, product: Product, operator_id: int) -> ProductKnowledgeProfile:
    existing = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product.id))
    old = profile_values(existing)
    facts = []
    references = []
    for field in ("product_name", "model_number", "category", "description", "material", "size", "surface_finish", "moq", "packaging", "oem_odm"):
        value = str(getattr(product, field, "") or "").strip()
        if value:
            facts.append((field, value)); references.append({"source_type": "PRODUCT", "source_id": product.id, "field": field})
    chunks = _relevant_chunks(db, product)
    for chunk in chunks:
        references.append({"source_type": "KNOWLEDGE_BASE", "document_id": chunk.document_id, "chunk_id": chunk.id})
    summary_parts = [value for field, value in facts if field in {"product_name", "model_number", "category", "description"}]
    summary = ". ".join(summary_parts[:4])[:1500]
    selling_points = [f"{field.replace('_', ' ').title()}: {value}" for field, value in facts if field in {"material", "size", "surface_finish", "packaging", "oem_odm"}]
    applications = [f"Product category: {product.category}"] if product.category else []
    target_markets: list[str] = []
    customer_types: list[str] = []
    for chunk in chunks:
        content = " ".join(chunk.content.split())[:300]
        if content:
            selling_points.append(f"Knowledge reference: {content}")
    missing = [field for field in FACT_FIELDS if not str(getattr(product, field, "") or "").strip()]
    sales_notes = "Confirm missing facts manually: " + ", ".join(missing) if missing else "Use only the recorded product facts."
    profile = existing or ProductKnowledgeProfile(product_id=product.id)
    profile.summary = summary
    profile.selling_points = json.dumps(selling_points, ensure_ascii=False)
    profile.applications = json.dumps(applications, ensure_ascii=False)
    profile.target_markets = json.dumps(target_markets)
    profile.customer_types = json.dumps(customer_types)
    profile.sales_notes = sales_notes
    profile.source_references = json.dumps(references, ensure_ascii=False)
    if existing is None:
        db.add(profile)
    db.flush()
    completeness = calculate_product_completeness(db, product)
    profile.faq_count = completeness["faq_count"]
    profile.completeness_score = completeness["score"]
    db.add(ProductKnowledgeAudit(
        product_id=product.id, action="MOCK_AI_GENERATE",
        old_value=json.dumps(old, ensure_ascii=False, default=str),
        new_value=json.dumps(profile_values(profile), ensure_ascii=False, default=str), operator_id=operator_id,
    ))
    db.commit(); db.refresh(profile)
    return profile


def generate_product_faqs(db: Session, product: Product, operator_id: int) -> list[ProductFAQ]:
    candidates = [
        ("PRODUCT", f"What is the model of {product.product_name or product.name}?", f"The recorded model is {product.model_number}." if product.model_number else "The model is not recorded and must be confirmed manually."),
        ("OEM", "Is OEM/ODM information available?", product.oem_odm or "OEM/ODM information is not recorded and must be confirmed manually."),
        ("QUALITY", "What product specifications are recorded?", "; ".join(filter(None, [product.material, product.size, product.surface_finish])) or "Material, size, and surface finish are not recorded and must be confirmed manually."),
        ("GENERAL", "What commercial information is recorded?", f"Recorded MOQ: {product.moq}." if product.moq else "Price, delivery time, certifications, and MOQ must be confirmed manually."),
    ]
    records = [ProductFAQ(product_id=product.id, question=q, answer=a, category=c, source_type="MOCK_AI") for c, q, a in candidates]
    db.add_all(records); db.flush()
    db.add(ProductKnowledgeAudit(
        product_id=product.id, action="MOCK_AI_FAQ_GENERATE", old_value="{}",
        new_value=json.dumps([{"question": r.question, "category": r.category} for r in records], ensure_ascii=False),
        operator_id=operator_id,
    ))
    profile = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product.id))
    if profile:
        profile.faq_count = (db.scalar(select(func.count(ProductFAQ.id)).where(ProductFAQ.product_id == product.id)) or 0)
    db.commit()
    for record in records: db.refresh(record)
    return records


def product_knowledge_context(db: Session, matched_products: list[dict]) -> tuple[list[dict], list[dict]]:
    enriched = [dict(item) for item in matched_products]
    sources = []
    for item in enriched:
        product_id = item.get("product_id")
        if not isinstance(product_id, int):
            continue
        profile = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product_id))
        if not profile:
            continue
        item["knowledge_summary"] = profile.summary
        item["selling_points"] = _loads(profile.selling_points, [])
        for field in ("summary", "selling_points", "applications", "sales_notes"):
            value = profile.summary if field == "summary" else profile.sales_notes if field == "sales_notes" else _loads(getattr(profile, field), [])
            if value:
                sources.append({"product_id": product_id, "knowledge_field": field, "source": "product_knowledge_profile", "summary": str(value)[:500]})
    return enriched, sources
