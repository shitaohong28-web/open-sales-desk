import re


CATEGORY_KEYWORDS = {
    "company": ("company", "factory", "founded", "manufacturer", "profile", "about us"),
    "product": ("product", "model", "material", "specification", "size", "surface"),
    "oem": ("oem", "odm", "custom", "customization", "private label", "logo"),
    "quality": ("quality", "certification", "certificate", "ce", "iso", "inspection", "test"),
    "shipping": ("shipping", "delivery", "lead time", "port", "freight", "shipment"),
    "payment": ("payment", "deposit", "balance", "t/t", "letter of credit", "l/c"),
    "faq": ("faq", "question", "answer", "how", "can we", "can you"),
}

HIGH_MARKERS = (
    "must",
    "only",
    "not allowed",
    "prohibited",
    "certification",
    "certificate",
    "payment",
    "deposit",
    "lead time",
    "warranty",
    "oem",
    "odm",
)


def _contains(text: str, keyword: str) -> bool:
    if re.fullmatch(r"[a-z0-9_-]+", keyword):
        return bool(re.search(rf"\b{re.escape(keyword)}\b", text))
    return keyword in text


def classify_chunk(content: str) -> tuple[str, str, str]:
    lowered = content.lower()
    scores = {
        category: sum(1 for keyword in keywords if _contains(lowered, keyword))
        for category, keywords in CATEGORY_KEYWORDS.items()
    }
    category = max(scores, key=scores.get)
    if scores[category] == 0:
        category = "faq"
    matched = [
        keyword
        for keywords in CATEGORY_KEYWORDS.values()
        for keyword in keywords
        if _contains(lowered, keyword)
    ]
    if any(_contains(lowered, marker) for marker in HIGH_MARKERS):
        importance = "HIGH"
    elif category != "faq" or len(content) >= 250:
        importance = "MEDIUM"
    else:
        importance = "LOW"
    return category, ", ".join(dict.fromkeys(matched)), importance


def chunk_text(content: str, minimum: int = 500, maximum: int = 1000) -> list[dict]:
    normalized = re.sub(r"[ \t]+", " ", content.replace("\r\n", "\n")).strip()
    raw_parts = [
        part.strip()
        for part in re.split(r"\n{2,}|(?<=[.!?。！？])\s+", normalized)
        if part.strip()
    ]
    parts = []
    for part in raw_parts:
        while len(part) > maximum:
            split_at = part.rfind(" ", 0, maximum)
            if split_at < minimum:
                split_at = maximum
            parts.append(part[:split_at].strip())
            part = part[split_at:].strip()
        if part:
            parts.append(part)

    chunks = []
    current = ""
    for part in parts:
        candidate = f"{current}\n{part}".strip() if current else part
        if current and len(candidate) > maximum:
            chunks.append(current)
            current = part
        else:
            current = candidate
        if len(current) >= minimum and (len(current) >= maximum * 0.8):
            chunks.append(current)
            current = ""
    if current:
        if chunks and len(current) < minimum // 2 and len(chunks[-1]) + len(current) + 1 <= maximum:
            chunks[-1] = f"{chunks[-1]}\n{current}"
        else:
            chunks.append(current)

    result = []
    for index, chunk in enumerate(chunks):
        category, keywords, importance = classify_chunk(chunk)
        result.append({
            "content": chunk,
            "chunk_index": index,
            "category": category,
            "keywords": keywords,
            "importance": importance,
        })
    return result
