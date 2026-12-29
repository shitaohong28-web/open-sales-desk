"""Standalone product marketing templates. Inputs are supplied facts, never inferred."""

from __future__ import annotations

import re


def clean_fact(value: str | None) -> str:
    if not isinstance(value, str):
        return ""
    fact = value.strip()
    if re.search(r"(?i)\b(?:unknown|pending|placeholder|tbd|n/a|to be confirmed)\b|待确认|待补充|未知|未填写|�", fact):
        return ""
    return fact


def product_content(
    name: str, model: str = "", category: str = "", description: str = "",
    features: list[str] | None = None, application: str = "", language: str = "en",
) -> dict:
    """Build the engine's six product fields with explicit gaps for missing evidence."""
    name, model, category = map(clean_fact, (name, model, category))
    zh = language == "zh"
    title = " - ".join(dict.fromkeys(filter(None, (name, model))))
    title = title or ("产品名称待确认" if zh else "Product identity to be confirmed")
    summary = clean_fact(description) or title
    points = list(dict.fromkeys(filter(None, map(clean_fact, features or []))))
    if not points:
        points = ["产品卖点待确认" if zh else "Product features to be confirmed"]
    applications = clean_fact(application) or ("适用场景待确认" if zh else "Applications to be confirmed")
    keywords = list(dict.fromkeys(filter(None, (name, model, category))))
    if zh:
        email = (
            f"主题：{title} 产品咨询\n\n您好！\n\n{summary}\n\n"
            "请告知您需要的规格、数量和目的地，方便我们逐项核对。\n\n销售团队"
        )
    else:
        email = (
            f"Subject: Product Inquiry Support - {title}\n\nDear Customer,\n\n"
            f"{summary}\n\nPlease share your required specifications, quantity and "
            "destination market so we can check the details.\n\nBest regards,\nSales Team"
        )
    return {
        "product_title": title,
        "description": summary,
        "features": points,
        "applications": applications,
        "seo_keywords": keywords,
        "email_template": email,
    }
