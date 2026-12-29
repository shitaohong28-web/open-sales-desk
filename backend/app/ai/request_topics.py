"""Deterministic acknowledgments. Never invent a price, delivery date or certification."""
import re

_TOPICS = (
    (r"sample (?:fees?|costs?|charg(?:e|es)|pric(?:e|ing))|样品费|打样费|样品价格", "sample fees"),
    (r"\blead[ -]?times?\b|\bdelivery (?:date|time|schedule)\b|交期|交货时间", "lead time"),
    (r"\bpackaging\b|\bpacking\b|包装", "packaging options"),
    (r"\b(?:shipping|freight) (?:cost|charge|fee|rate)s?\b|运费", "shipping costs"),
    (r"\bmoq\b|minimum order quantity|起订量", "minimum order quantity"),
)


def acknowledge(text: str) -> str:
    topics = [label for pattern, label in _TOPICS if re.search(pattern, text, re.I)]
    if not topics:
        return ""
    if len(topics) == 1:
        items = topics[0]
    else:
        items = ", ".join(topics[:-1]) + " and " + topics[-1]
    return "We have noted your questions about " + items + ". "
