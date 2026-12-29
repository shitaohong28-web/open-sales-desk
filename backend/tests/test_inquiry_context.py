"""Use actual mail parsing and accepted records, not a fabricated prompt."""
from email.message import EmailMessage
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.reply_generator import ReplyGenerator
from app.database import Base
from app.inbound_mail import parse_eml
from app.intake_store import ingest
from app.inquiry_context import inquiry_input
from app.main import analyze_existing_inquiry, find_product_matches, match_products
from app.models import Inquiry, Product, User


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_AI", "true")
    engine = create_engine("sqlite:///" + str(tmp_path / "context.db"))
    Base.metadata.create_all(engine)
    with sessionmaker(engine, autoflush=False)() as db:
        db.add(User(username="owner", display_name="Owner", email="owner@example.test",
                    password_hash="", role="ADMIN", status="ACTIVE"))
        for model, name in [("PX-410", "Field Desk"), ("PX-41", "Pen"), ("PX-88", "Wooden Chair")]:
            db.add(Product(name=name, product_name=name, model_number=model, sku=model,
                           description="Portable and available for order."))
        db.commit()
        yield db
    engine.dispose()


def mail(index, text, parent=0, sender="buyer@example.test"):
    item = EmailMessage()
    item["From"] = sender
    item["Subject"] = "RFQ" if not parent else "Re: RFQ"
    item["Message-ID"] = f"<{index}@example.test>"
    item["Date"] = f"Mon, 02 Feb 2026 10:{index:02}:00 +0000"
    if parent:
        item["In-Reply-To"] = f"<{parent}@example.test>"
    item.set_content(text)
    return parse_eml(item.as_bytes())


def create(db):
    status, rec = ingest(db, mail(1, "Please quote PX-410, quantity: 800 pcs. Please confirm lead time and packaging."), "imap")
    assert status == "accepted"
    db.commit()
    return db.get(Inquiry, rec.inquiry_id)


def test_follow_up_has_latest_quantity_and_sample_request(session):
    db = session
    owner = db.query(User).one()
    entry = create(db)
    original = entry.content
    entry.analysis_result = '{"quantity":"800"}'
    entry.matched_products = '[{"product_id":1}]'
    db.commit()
    state, reply = ingest(db, mail(2, "Please quote 920 pcs now and include the sample fee.\n"
                                     "On Monday, Pat wrote:\n> Quote PX-88, 3000 pcs.", 1), "imap")
    assert state == "accepted" and reply.inquiry_id == entry.id
    db.commit()
    assert entry.analysis_result is None and entry.matched_products == "[]"
    text = inquiry_input(db, entry, original)
    assert "sample fee" in text and "PX-88" not in text and text.count("800 pcs") == 1
    result = analyze_existing_inquiry(entry.id, current_user=owner, db=db)
    assert result.quantity == "920" and result.product == "PX-410"
    assert "sample fee" in result.requirements and "sample fees" in result.suggested_reply
    assert entry.content == original
    draft = ReplyGenerator._generate_mock(text, [], "follow_up", [])
    assert "sample fees" in draft["body"] and "lead time" in draft["body"]
    assert "What quantity" not in draft["body"]
    matches = match_products(SimpleNamespace(inquiry_id=entry.id, requirement_text=original,
                                            limit=5), current_user=owner, db=db)
    assert [m.model_number for m in matches] == ["PX-410"]


def test_unrelated_and_pending_mail_never_added(session):
    db = session
    original = create(db)
    action, _ = ingest(db, mail(3, "Please consider a confidential discount.", 1, "other@example.test"), "imap")
    assert action == "review"
    ingest(db, mail(4, "Please quote an unrelated 200 pcs.", 0, "second@example.test"), "imap")
    db.commit()
    assert inquiry_input(db, original, original.content) == original.content
    assert inquiry_input(db, original, "my own text") == "my own text"


def test_five_most_recent_messages_keep_the_original(session):
    db = session
    original = create(db)
    for i in range(2, 9):
        assert ingest(db, mail(i, f"Please add option {i}.", 1), "imap")[0] == "accepted"
    db.commit()
    context = inquiry_input(db, original, original.content)
    assert context.startswith("Please add option 8.") and context.endswith(original.content)
    assert context.count("Please add option") == 5 and "option 3." not in context


def test_common_words_and_partial_terms_are_not_product_evidence(session):
    assert not find_product_matches(session, "Could you open and confirm the available order information?")
    assert [p.model_number for p in find_product_matches(session, "Please quote a pen.")] == ["PX-41"]
    assert [p.model_number for p in find_product_matches(session, "报价PX-88，另请报价PX-410。")] == ["PX-88", "PX-410"]
