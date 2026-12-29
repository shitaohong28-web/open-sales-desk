"""Only a user's explicit status change may reopen or rewind a sale."""
from sqlalchemy import update
from sqlalchemy.orm import Session

from .models import Inquiry

PREPARATION = ("NEW", "ANALYZED", "PRODUCT_MATCHED", "REPLY_DRAFTED")


def advance_preparation(db: Session, inquiry: Inquiry, milestone: str) -> None:
    """Persist work but do not overwrite a newer stage set while it was running."""
    earlier = PREPARATION[:PREPARATION.index(milestone)]
    db.flush()
    db.execute(
        update(Inquiry)
        .where(Inquiry.id == inquiry.id, Inquiry.status.in_(earlier))
        .values(status=milestone)
        .execution_options(synchronize_session=False)
    )
    db.refresh(inquiry, attribute_names=["status", "first_response_at"])
