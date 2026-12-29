"""Read-only product sales analytics and deterministic recommendation rules."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from .time_utils import utc_now
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Customer, Inquiry, Product, ProductSalesMetric, ReplyHistory, SalesPipeline


def _json_products(value: str) -> list[dict]:
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []


def _scope_inquiries(db: Session, owner_id: int | None) -> list[Inquiry]:
    statement = select(Inquiry)
    if owner_id is not None:
        statement = statement.where(Inquiry.owner_id == owner_id)
    return list(db.scalars(statement).all())


def _product_id(db: Session, item: dict, models: dict[str, int]) -> int | None:
    raw = item.get("product_id")
    if isinstance(raw, int) and db.get(Product, raw) is not None:
        return raw
    model = str(item.get("model_number") or "").strip()
    return models.get(model) if model else None


def calculate_product_metrics(db: Session, owner_id: int | None = None) -> list[dict]:
    products = list(db.scalars(select(Product).order_by(Product.id)).all())
    product_map = {item.id: item for item in products}
    model_map = {item.model_number: item.id for item in products if item.model_number}
    inquiries = _scope_inquiries(db, owner_id)
    inquiry_ids = [item.id for item in inquiries]
    reply_counts = Counter()
    stages: dict[int, str] = {}
    if inquiry_ids:
        reply_counts.update(
            inquiry_id for inquiry_id in db.scalars(
                select(ReplyHistory.inquiry_id).where(ReplyHistory.inquiry_id.in_(inquiry_ids))
            ).all()
        )
        stages = dict(db.execute(
            select(SalesPipeline.inquiry_id, SalesPipeline.stage).where(
                SalesPipeline.inquiry_id.in_(inquiry_ids)
            )
        ).all())

    stats = defaultdict(lambda: {
        "match_count": 0, "inquiry_ids": set(), "reply_count": 0,
        "won_count": 0, "lost_count": 0,
    })
    for inquiry in inquiries:
        seen: set[int] = set()
        for item in _json_products(inquiry.matched_products):
            product_id = _product_id(db, item, model_map)
            if product_id is None:
                continue
            stats[product_id]["match_count"] += 1
            seen.add(product_id)
        for product_id in seen:
            record = stats[product_id]
            record["inquiry_ids"].add(inquiry.id)
            record["reply_count"] += reply_counts[inquiry.id]
            record["won_count"] += stages.get(inquiry.id) == "WON"
            record["lost_count"] += stages.get(inquiry.id) == "LOST"

    result = []
    for product_id, record in stats.items():
        product = product_map[product_id]
        inquiry_count = len(record["inquiry_ids"])
        won_count = int(record["won_count"])
        result.append({
            "product_id": product.id,
            "product_name": product.product_name or product.name,
            "model_number": product.model_number,
            "category": product.category,
            "match_count": record["match_count"],
            "inquiry_count": inquiry_count,
            "reply_count": record["reply_count"],
            "won_count": won_count,
            "lost_count": int(record["lost_count"]),
            "conversion_rate": round(won_count / inquiry_count * 100, 2) if inquiry_count else 0,
        })
    return sorted(result, key=lambda item: (-item["match_count"], -item["won_count"], item["product_id"]))


def save_product_metrics_snapshot(db: Session) -> list[ProductSalesMetric]:
    calculated_at = utc_now()
    records = [ProductSalesMetric(
        product_id=item["product_id"], match_count=item["match_count"],
        inquiry_count=item["inquiry_count"], reply_count=item["reply_count"],
        won_count=item["won_count"], lost_count=item["lost_count"],
        conversion_rate=item["conversion_rate"], last_calculated_at=calculated_at,
    ) for item in calculate_product_metrics(db)]
    db.add_all(records)
    db.commit()
    for record in records:
        db.refresh(record)
    return records


def country_product_metrics(db: Session, owner_id: int | None = None) -> list[dict]:
    inquiries = _scope_inquiries(db, owner_id)
    products = list(db.scalars(select(Product)).all())
    product_map = {item.id: item for item in products}
    model_map = {item.model_number: item.id for item in products if item.model_number}
    counts: dict[str, Counter] = defaultdict(Counter)
    for inquiry in inquiries:
        customer = db.get(Customer, inquiry.customer_id) if inquiry.customer_id else None
        country = (customer.country if customer else "") or "Unknown"
        seen = {
            product_id for item in _json_products(inquiry.matched_products)
            if (product_id := _product_id(db, item, model_map)) is not None
        }
        counts[country].update(seen)
    return [{
        "country": country,
        "products": [{
            "product_id": product_id,
            "product_name": product_map[product_id].product_name or product_map[product_id].name,
            "model_number": product_map[product_id].model_number,
            "inquiry_count": count,
        } for product_id, count in product_counts.most_common()],
    } for country, product_counts in sorted(counts.items())]


def recommend_products(db: Session, inquiry: Inquiry, owner_id: int | None = None, limit: int = 5) -> list[dict]:
    products = list(db.scalars(select(Product)).all())
    metrics = {item["product_id"]: item for item in calculate_product_metrics(db, owner_id)}
    country_rows = country_product_metrics(db, owner_id)
    customer = db.get(Customer, inquiry.customer_id) if inquiry.customer_id else None
    country = (customer.country if customer else "") or "Unknown"
    country_counts = {
        item["product_id"]: item["inquiry_count"]
        for row in country_rows if row["country"] == country for item in row["products"]
    }
    max_heat = max((item["match_count"] for item in metrics.values()), default=0)
    max_country = max(country_counts.values(), default=0)
    tokens = set(re.findall(r"[\w\u4e00-\u9fff-]+", inquiry.content.lower()))
    completeness = sum((bool(inquiry.content.strip()), bool(inquiry.customer_id), bool(country != "Unknown"), bool(_json_products(inquiry.matched_products))))
    completeness_score = completeness / 4 * 20
    recommendations = []
    for product in products:
        fields = [product.model_number, product.product_name, product.category, product.material, product.keywords, product.description]
        product_tokens = set(re.findall(r"[\w\u4e00-\u9fff-]+", " ".join(fields).lower()))
        overlap = tokens & product_tokens
        requirement_score = min(40.0, len(overlap) * 8.0)
        if product.model_number and product.model_number.lower() in inquiry.content.lower():
            requirement_score = 40.0
        heat_score = (metrics.get(product.id, {}).get("match_count", 0) / max_heat * 20) if max_heat else 0
        country_score = (country_counts.get(product.id, 0) / max_country * 20) if max_country else 0
        reasons = []
        if overlap:
            reasons.append(f"需求关键词匹配：{', '.join(sorted(overlap)[:5])}")
        else:
            reasons.append("需求文本未发现直接关键词匹配")
        reasons.append(f"历史热度贡献 {heat_score:.1f}/20")
        reasons.append(f"{country} 市场偏好贡献 {country_score:.1f}/20")
        reasons.append(f"客户需求完整度贡献 {completeness_score:.1f}/20")
        recommendations.append({
            "product_id": product.id, "product_name": product.product_name or product.name,
            "model_number": product.model_number,
            "score": round(requirement_score + heat_score + country_score + completeness_score, 2),
            "reasons": reasons,
        })
    return sorted(recommendations, key=lambda item: (-item["score"], item["product_id"]))[:limit]
