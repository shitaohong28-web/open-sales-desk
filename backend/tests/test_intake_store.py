from datetime import datetime
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.inbound_mail import Incoming, parse_message
from app.intake_store import describe, ingest, last_contact_dates, review
from app.models import Customer, FollowUpTask, Inquiry, User


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(username="tester", role="ADMIN", email="tester@example.test"))
        db.commit()
        yield db
    engine.dispose()


def website(**changes):
    data = dict(channel="website", external_id="identifier", email="a@example.test",
                name="Test", company="Test company", phone="+1 123", models="A",
                quantity="20", message="Need price", categories="Components",
                disposition="accept", received_at="2024-01-02T10:00:00+08:00")
    return Incoming(**{**data, **changes})


def test_conflicting_site_fields(session):
    _, record = ingest(session, website(), "webhook")
    assert describe(record)["categories"] == "Components"
    assert ingest(session, website(external_id="IDENTIFIER", phone="+1-123",
                                   message=" NEED   PRICE "), "imap")[0] == "duplicate"
    for field in ("models", "quantity", "company", "name", "phone", "email", "categories"):
        value = "b@example.test" if field == "email" else "different"
        with pytest.raises(HTTPException) as exc:
            ingest(session, website(**{field: value}), "webhook")
        assert exc.value.status_code == 409
        state, conflict = ingest(session, website(**{field: value}), "imap")
        assert state == "review"
        assert describe(conflict)[field] == value
        assert ingest(session, website(**{field: value}), "imap")[0] == "duplicate"
    assert len(session.scalars(select(Inquiry)).all()) == 1


def test_identity_gate(session):
    actor = session.scalar(select(User))
    item = parse_message("a@example.test", "Quote", "Please send quote", reply_to="b@example.test")
    _, record = ingest(session, item, "imap")
    assert describe(record)["requires_identity"]
    for email in (None, "bad", "relay@formsubmit.co", "relay@sub.formsubmit.co"):
        with pytest.raises(HTTPException):
            review(session, record.id, actor, "accept", None, email)
    assert not session.scalar(select(Customer))
    review(session, record.id, actor, "accept", None, "buyer@example.test")
    assert session.scalar(select(Customer)).email == "buyer@example.test"
    assert not describe(record)["requires_identity"]
    _, relay = ingest(session, website(email="relay@formsubmit.co"), "webhook")
    assert relay.state == "review"


def test_legacy_pending_identity(session):
    actor = session.scalar(select(User))
    _, record = ingest(session, parse_message("buyer@example.test", "Hello", "Message"), "imap")
    detail = json.loads(record.detail)
    detail.pop("requires_identity")
    record.detail = json.dumps(detail)
    session.flush()
    assert describe(record)["requires_identity"]
    with pytest.raises(HTTPException):
        review(session, record.id, actor, "accept", None)
    review(session, record.id, actor, "accept", None, "buyer@example.test")
    assert not describe(record)["requires_identity"]


@pytest.mark.parametrize("assigned", [True, False])
def test_follow_up_and_original_times(session, assigned):
    actor = session.scalar(select(User))
    root = parse_message("a@example.test", "Quote", "Please quote", "<original@test>", "2024-01-01")
    _, record = ingest(session, root, "imap")
    inquiry = session.get(Inquiry, record.inquiry_id)
    inquiry.owner_id = actor.id if assigned else None
    inquiry.first_response_at = datetime(2024, 1, 2)
    inquiry.status = "REPLIED"
    session.commit()
    for i in range(2):
        reply = parse_message("a@example.test", "Re: Quote", "Thanks", f"<reply{i}@test>", f"2024-01-0{3+i}")
        reply.reply_reference = "<original@test>"
        assert ingest(session, reply, "imap")[0] == "accepted"
    manual = parse_message("a@example.test", "Re: Quote", "Thanks", "<manual@test>", "2024-01-05")
    _, record = ingest(session, manual, "eml")
    review(session, record.id, actor, "link", inquiry.id)
    session.flush()
    tasks = session.scalars(select(FollowUpTask)).all()
    assert len(tasks) == 1 and tasks[0].owner_id == inquiry.owner_id
    assert inquiry.first_response_at == datetime(2024, 1, 2)
    assert last_contact_dates(session, [inquiry.customer_id])[inquiry.customer_id] == datetime(2024, 1, 5)
    inquiry.status = "CLOSED"
    tasks[0].status = "COMPLETED"
    session.commit()
    _, record = ingest(session, parse_message("a@example.test", "Re: Quote", "Thanks", "<next@test>"), "eml")
    review(session, record.id, actor, "link", inquiry.id)
    assert len(session.scalars(select(FollowUpTask)).all()) == 1
