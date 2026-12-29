"""Read only accepted messages for one already-authorized inquiry."""
import json
import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .intake_store import IntakeRecord
from .models import Inquiry

_QUOTED = re.compile(
    r"^(?:>+|--\s*$|-{2,}\s*(?:Original Message|Forwarded message|原始邮件)|"
    r"On .{1,500}wrote:\s*$|在.{1,300}写道[：:]\s*$|(?:From|发件人)\s*[:：].+@)",
    re.IGNORECASE,
)


def _excerpt(raw: str) -> str:
    clean = []
    for line in raw.splitlines():
        if _QUOTED.match(line.strip()):
            break
        clean.append(line.strip())
    return "\n".join(line for line in clean if line).strip()[:1200]


def inquiry_input(db: Session, inquiry: Optional[Inquiry], text: str) -> str:
    """Keep manual input intact. On the detail page, include the latest accepted additions."""
    if inquiry is None or text.strip() != inquiry.content.strip():
        return text
    rows = db.scalars(
        select(IntakeRecord.detail)
        .where(IntakeRecord.inquiry_id == inquiry.id, IntakeRecord.state == "accepted",
               IntakeRecord.receipt != (inquiry.source_reference or ""))
        .order_by(IntakeRecord.arrived_at.desc(), IntakeRecord.id.desc())
        .limit(5)
    ).all()
    additions = []
    for row in rows:
        try:
            data = json.loads(row)
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict) or data.get("requires_identity"):
            continue
        body = _excerpt(str(data.get("message") or ""))
        if body and body not in additions and body not in text:
            additions.append(body)
    # Subject, contact, message identifiers and unconfirmed rows stay out of the context.
    return "\n\n".join([*additions, text])


_STOP = frozenset("""
a an the to of for and or with as if in is our my your from at by do you me i we us
can could would should will may have has need please thanks thank want like get this
that are there it about any also only on be more how what much their looking send
include offer confirm available price prices pricing quote quotes quotation inquiry
rfq re fw fwd information details request products product items item model pcs pieces
sets units order time lead delivery email contact using use cost
""".split())


def product_tokens(text: str) -> set[str]:
    return {
        word for word in re.findall(r"[a-z0-9]+(?:[-_][a-z0-9]+)*|[\u4e00-\u9fff]+", text.casefold())
        if len(word) > 1 and not word.isdigit() and word not in _STOP
    }


def mentioned(phrase: str, text: str) -> bool:
    """Prevent short words like 'pen' from matching inside 'open'."""
    if not phrase or phrase in _STOP or phrase.isdigit():
        return False
    left = r"(?<![a-z0-9_-])" if re.match("[a-z0-9]", phrase) else ""
    right = r"(?![a-z0-9_-])" if re.search("[a-z0-9]$", phrase) else ""
    return bool(re.search(left + re.escape(phrase) + right, text))
