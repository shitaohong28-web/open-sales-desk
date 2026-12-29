"""Deterministic safety checks for generated sales replies.

The validator deliberately uses local, explainable rules instead of an AI model.
It flags concrete commercial claims that are risky when the reply's cited
knowledge does not explicitly support them.  Questions, negations, and wording
that clearly says a fact still needs confirmation are treated as low risk.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any


_CATEGORY_ORDER = ("price", "inventory", "certification", "delivery")
_SEVERITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}

_SENTENCE_SPLIT_RE = re.compile(r"(?:\r?\n)+|(?<=[.!?;])\s+")
_SPACE_RE = re.compile(r"\s+")

_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:(?P<prefix>US\$|USD|EUR|GBP|CNY|RMB|JPY|\$|€|£|¥)\s*"
    r"(?P<prefix_amount>\d[\d,]*(?:\.\d+)?)|"
    r"(?P<suffix_amount>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<suffix>USD|EUR|GBP|CNY|RMB|JPY))",
    re.IGNORECASE,
)
_PLAIN_PRICE_RE = re.compile(
    r"\b(?:unit\s+price|price)\s*(?:is|:|of)\s*"
    r"(?P<amount>\d[\d,]*(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_PRICE_CONTEXT_RE = re.compile(
    r"\b(?:price|pricing|cost|quotation|quote|FOB|CIF|EXW)\b|[$€£¥]",
    re.IGNORECASE,
)

_INVENTORY_CONTEXT_RE = re.compile(
    r"\b(?:stock|inventory|availability|available)\b", re.IGNORECASE
)
_POSITIVE_INVENTORY_RE = re.compile(
    r"\b(?:"
    r"in\s+stock|"
    r"ready\s+stock|"
    r"stock\s+(?:is\s+)?available|"
    r"available\s+(?:in|from)\s+stock|"
    r"inventory\s+(?:is\s+)?available|"
    r"we\s+(?:currently\s+)?have\s+"
    r"\d[\d,]*\s*(?:pcs?|pieces?|units?|sets?|cartons?|containers?)"
    r")\b",
    re.IGNORECASE,
)
_STOCK_QUANTITY_RE = re.compile(
    r"\b(?P<amount>\d[\d,]*)\s*"
    r"(?P<unit>pcs?|pieces?|units?|sets?|cartons?|containers?)\b",
    re.IGNORECASE,
)

_CERTIFICATION_RE = re.compile(
    r"\b(?:"
    r"ISO\s*\d{4,5}(?::\d{4})?|ISO|"
    r"CE|UL|RoHS|REACH|FDA|SGS|BSCI|FSC|ETL|FCC|CSA|"
    r"TUV|TÜV"
    r")\b",
    re.IGNORECASE,
)
_CERTIFICATION_CLAIM_RE = re.compile(
    r"\b(?:"
    r"certified|certification|certificate|compliant|compliance|"
    r"approved|accredited|meets?|holds?|has|have"
    r")\b",
    re.IGNORECASE,
)

_DELIVERY_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"lead\s*time|deliver(?:y|ed|ing)?|ship(?:ment|ping|ped)?|"
    r"dispatch(?:ed|ing)?|ready\s+to\s+ship"
    r")\b",
    re.IGNORECASE,
)
_TIME_WINDOW_RE = re.compile(
    r"\b(?P<amount>\d+(?:\s*(?:-|–|to)\s*\d+)?)\s*"
    r"(?:(?P<modifier>business|working|calendar)\s+)?"
    r"(?P<unit>hours?|days?|weeks?|months?)\b",
    re.IGNORECASE,
)
_DELIVERY_DATE_RE = re.compile(
    r"\b(?:by|before|on)\s+("
    r"\d{4}-\d{1,2}-\d{1,2}|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+\d{1,2}(?:,\s*\d{4})?"
    r")\b",
    re.IGNORECASE,
)
_IMMEDIATE_DELIVERY_RE = re.compile(
    r"\b(?:ship|dispatch|deliver)\s+(?:it\s+)?immediately\b|"
    r"\bready\s+to\s+ship\b",
    re.IGNORECASE,
)

# These phrases make clear that no factual promise is being made yet.
_CONFIRMATION_RE = re.compile(
    r"(?:"
    r"\bplease\s+(?:confirm|advise|let\s+us\s+know)\b|"
    r"\b(?:we|I)\s+(?:need|will|would\s+like)\s+to\s+"
    r"(?:check|confirm|verify)\b|"
    r"\bsubject\s+to\s+(?:final\s+)?confirmation\b|"
    r"\bto\s+be\s+confirmed\b|"
    r"\b(?:not\s+yet|currently\s+not)\s+confirmed\b|"
    r"\b(?:cannot|can't|can\s+not|unable\s+to)\s+"
    r"(?:confirm|guarantee|promise)\b|"
    r"\b(?:once|after|when)\b.{0,45}\bconfirmed\b|"
    r"\bpending\s+(?:our\s+)?confirmation\b"
    r")",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"(?:\?|"
    r"\b(?:could|would|can)\s+you\b|"
    r"\bdo\s+you\s+(?:require|need)\b|"
    r"\bwhether\b)",
    re.IGNORECASE,
)
_NEGATED_CLAIM_RE = re.compile(
    r"\b(?:"
    r"not\s+(?:in\s+stock|available|certified|guaranteed)|"
    r"no\s+(?:stock|inventory|certification|certificate)|"
    r"do\s+not\s+(?:claim|guarantee|promise)"
    r")\b",
    re.IGNORECASE,
)
_QUALIFIED_RE = re.compile(
    r"\b(?:"
    r"estimated|estimate|indicative|tentative|approximately|around|"
    r"about|typically|generally|expected|may|might"
    r")\b",
    re.IGNORECASE,
)

_SOURCE_TEXT_FIELDS = (
    "content",
    "excerpt",
    "quote",
    "text",
    "chunk_content",
)


def _normalise_text(value: str) -> str:
    return _SPACE_RE.sub(" ", value).strip().casefold()


def _normalise_number(value: str) -> str:
    compact = value.replace(",", "").strip()
    if "." in compact:
        compact = compact.rstrip("0").rstrip(".")
    return compact.lstrip("0") or "0"


def _normalise_currency(value: str) -> str:
    currency = value.upper()
    return {
        "$": "USD",
        "US$": "USD",
        "€": "EUR",
        "£": "GBP",
        "RMB": "CNY",
        # The symbol can mean CNY or JPY, so retain it rather than guessing.
        "¥": "¥",
    }.get(currency, currency)


def _money_anchors(text: str) -> set[tuple[str, str]]:
    anchors: set[tuple[str, str]] = set()
    for match in _CURRENCY_AMOUNT_RE.finditer(text):
        currency = match.group("prefix") or match.group("suffix") or ""
        amount = match.group("prefix_amount") or match.group("suffix_amount") or ""
        anchors.add((_normalise_currency(currency), _normalise_number(amount)))
    for match in _PLAIN_PRICE_RE.finditer(text):
        anchors.add(("", _normalise_number(match.group("amount"))))
    return anchors


def _stock_anchors(text: str) -> set[tuple[str, str]]:
    return {
        (_normalise_number(match.group("amount")), match.group("unit").casefold())
        for match in _STOCK_QUANTITY_RE.finditer(text)
    }


def _certification_anchors(text: str) -> set[str]:
    return {
        re.sub(r"\s+", "", match.group(0)).casefold()
        for match in _CERTIFICATION_RE.finditer(text)
    }


def _time_anchors(text: str) -> set[tuple[str, str]]:
    anchors: set[tuple[str, str]] = set()
    for match in _TIME_WINDOW_RE.finditer(text):
        amount = re.sub(r"\s+", "", match.group("amount")).replace("–", "-")
        amount = amount.replace("to", "-")
        unit = match.group("unit").casefold().rstrip("s")
        anchors.add((amount, unit))
    return anchors


def _date_anchors(text: str) -> set[str]:
    return {
        _normalise_text(match.group(1))
        for match in _DELIVERY_DATE_RE.finditer(text)
    }


def _is_confirmation_or_question(text: str) -> bool:
    return bool(
        _CONFIRMATION_RE.search(text)
        or _QUESTION_RE.search(text)
        or _NEGATED_CLAIM_RE.search(text)
    )


def _iter_source_fragments(
    knowledge_sources: Iterable[Mapping[str, Any] | str] | None,
) -> list[str]:
    fragments: list[str] = []
    for source in knowledge_sources or ():
        if isinstance(source, str):
            source_text = source
        elif isinstance(source, Mapping):
            source_text = next(
                (
                    str(source[field])
                    for field in _SOURCE_TEXT_FIELDS
                    if source.get(field)
                ),
                "",
            )
        else:
            continue
        fragments.extend(
            part.strip()
            for part in _SENTENCE_SPLIT_RE.split(source_text)
            if part.strip()
        )
    return fragments


def _price_supported(claim: str, evidence: str) -> bool:
    if _is_confirmation_or_question(evidence):
        return False
    if _QUALIFIED_RE.search(evidence) and not _QUALIFIED_RE.search(claim):
        return False
    claim_anchors = _money_anchors(claim)
    evidence_anchors = _money_anchors(evidence)
    if not claim_anchors or not _PRICE_CONTEXT_RE.search(evidence):
        return False
    for currency, amount in claim_anchors:
        if currency:
            if (currency, amount) not in evidence_anchors:
                return False
        elif not any(evidence_amount == amount for _, evidence_amount in evidence_anchors):
            return False
    return True


def _inventory_supported(claim: str, evidence: str) -> bool:
    if _is_confirmation_or_question(evidence):
        return False
    if _QUALIFIED_RE.search(evidence) and not _QUALIFIED_RE.search(claim):
        return False
    if not _POSITIVE_INVENTORY_RE.search(evidence):
        return False
    claim_anchors = _stock_anchors(claim)
    if not claim_anchors:
        return True
    return claim_anchors.issubset(_stock_anchors(evidence))


def _certification_supported(claim: str, evidence: str) -> bool:
    if _is_confirmation_or_question(evidence):
        return False
    if _QUALIFIED_RE.search(evidence) and not _QUALIFIED_RE.search(claim):
        return False
    claim_anchors = _certification_anchors(claim)
    return bool(
        claim_anchors
        and claim_anchors.issubset(_certification_anchors(evidence))
        and _CERTIFICATION_CLAIM_RE.search(evidence)
    )


def _delivery_supported(claim: str, evidence: str) -> bool:
    if _is_confirmation_or_question(evidence):
        return False
    if _QUALIFIED_RE.search(evidence) and not _QUALIFIED_RE.search(claim):
        return False
    if not _DELIVERY_CONTEXT_RE.search(evidence):
        return False
    claim_times = _time_anchors(claim)
    claim_dates = _date_anchors(claim)
    if claim_times and not claim_times.issubset(_time_anchors(evidence)):
        return False
    if claim_dates and not claim_dates.issubset(_date_anchors(evidence)):
        return False
    if _IMMEDIATE_DELIVERY_RE.search(claim) and not _IMMEDIATE_DELIVERY_RE.search(
        evidence
    ):
        return False
    return bool(claim_times or claim_dates or _IMMEDIATE_DELIVERY_RE.search(claim))


def _claim_supported(category: str, claim: str, source_fragments: list[str]) -> bool:
    support_checks = {
        "price": _price_supported,
        "inventory": _inventory_supported,
        "certification": _certification_supported,
        "delivery": _delivery_supported,
    }
    check = support_checks[category]
    return any(check(claim, evidence) for evidence in source_fragments)


def _short_quote(text: str, limit: int = 180) -> str:
    compact = _SPACE_RE.sub(" ", text).strip()
    return compact if len(compact) <= limit else compact[: limit - 1].rstrip() + "…"


def _add_warning(
    findings: list[tuple[str, str]],
    category: str,
    severity: str,
    reason: str,
    sentence: str,
) -> None:
    findings.append(
        (
            severity,
            f"{category.upper()} [{severity}]: {reason} "
            f'Statement: "{_short_quote(sentence)}"',
        )
    )


def validate_reply(
    subject: str,
    body: str,
    knowledge_sources: Iterable[Mapping[str, Any] | str] | None = None,
) -> dict[str, Any]:
    """Validate a proposed sales reply using deterministic local rules.

    Args:
        subject: Email subject.
        body: Email body.
        knowledge_sources: Optional citation objects or strings. Citation objects
            may expose text through ``content``, ``excerpt``, ``quote``, ``text``,
            or ``chunk_content``.

    Returns:
        A dictionary containing ``risk_level`` (LOW/MEDIUM/HIGH), a list of
        human-readable ``warnings``, and the ordered ``detected_categories``.

    A cited source only mitigates a risk when the relevant facts match. For
    example, a USD 5.00 claim needs a USD 5.00 price citation; merely providing
    an unrelated source does not make it safe.
    """

    combined = "\n".join(part for part in (subject or "", body or "") if part)
    sentences = [
        sentence.strip()
        for sentence in _SENTENCE_SPLIT_RE.split(combined)
        if sentence.strip()
    ]
    source_fragments = _iter_source_fragments(knowledge_sources)
    detected: set[str] = set()
    findings: list[tuple[str, str]] = []

    for sentence in sentences:
        is_confirmation = _is_confirmation_or_question(sentence)
        is_qualified = bool(_QUALIFIED_RE.search(sentence))

        money_claim = bool(_money_anchors(sentence) and _PRICE_CONTEXT_RE.search(sentence))
        if money_claim:
            detected.add("price")
            if (
                not is_confirmation
                and not _claim_supported("price", sentence, source_fragments)
            ):
                severity = "MEDIUM" if is_qualified else "HIGH"
                _add_warning(
                    findings,
                    "price",
                    severity,
                    "Specific pricing is not explicitly supported by the cited knowledge.",
                    sentence,
                )

        inventory_claim = bool(_POSITIVE_INVENTORY_RE.search(sentence))
        if inventory_claim or (
            _INVENTORY_CONTEXT_RE.search(sentence) and is_confirmation
        ):
            detected.add("inventory")
        if (
            inventory_claim
            and not is_confirmation
            and not _claim_supported("inventory", sentence, source_fragments)
        ):
            severity = "MEDIUM" if is_qualified else "HIGH"
            _add_warning(
                findings,
                "inventory",
                severity,
                "Positive stock or inventory availability is not explicitly supported.",
                sentence,
            )

        cert_claim = bool(
            _CERTIFICATION_RE.search(sentence)
            and (
                _CERTIFICATION_CLAIM_RE.search(sentence)
                or re.search(r"\bcertified\b", sentence, re.IGNORECASE)
            )
        )
        if cert_claim or (
            _CERTIFICATION_RE.search(sentence) and is_confirmation
        ):
            detected.add("certification")
        if (
            cert_claim
            and not is_confirmation
            and not _claim_supported("certification", sentence, source_fragments)
        ):
            severity = "MEDIUM" if is_qualified else "HIGH"
            _add_warning(
                findings,
                "certification",
                severity,
                "Certification or compliance is not explicitly supported by the cited knowledge.",
                sentence,
            )

        delivery_claim = bool(
            _DELIVERY_CONTEXT_RE.search(sentence)
            and (
                _TIME_WINDOW_RE.search(sentence)
                or _DELIVERY_DATE_RE.search(sentence)
                or _IMMEDIATE_DELIVERY_RE.search(sentence)
            )
        )
        if delivery_claim or (
            _DELIVERY_CONTEXT_RE.search(sentence) and is_confirmation
        ):
            detected.add("delivery")
        if (
            delivery_claim
            and not is_confirmation
            and not _claim_supported("delivery", sentence, source_fragments)
        ):
            severity = "MEDIUM" if is_qualified else "HIGH"
            _add_warning(
                findings,
                "delivery",
                severity,
                "A delivery or lead-time commitment is not explicitly supported.",
                sentence,
            )

    risk_level = "LOW"
    if findings:
        risk_level = max(findings, key=lambda item: _SEVERITY_RANK[item[0]])[0]

    return {
        "risk_level": risk_level,
        "warnings": [message for _, message in findings],
        "detected_categories": [
            category for category in _CATEGORY_ORDER if category in detected
        ],
    }


__all__ = ["validate_reply"]
