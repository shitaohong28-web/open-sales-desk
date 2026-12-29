"""Repeat normal sales actions without moving an inquiry backwards."""
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.main import analyze_existing_inquiry, match_products, save_reply_history
from app.models import FollowUpTask, Inquiry, Product, User


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MOCK_AI", "true")
    engine = create_engine("sqlite:///" + str(tmp_path / "checks.db"))
    Base.metadata.create_all(engine)
    make = sessionmaker(engine, autoflush=False, expire_on_commit=False)
    with make() as db:
        db.add(User(username="staff", display_name="Staff", email="staff@example.test",
                    password_hash="", role="ADMIN", status="ACTIVE"))
        db.add(Product(name="Desk", sku="FB-42", model_number="FB-42", product_name="Desk"))
        db.commit()
        yield db, make
    engine.dispose()


def draft(db, inquiry):
    return save_reply_history(db, inquiry, "Product information", "Thank you for your inquiry.",
                              "initial", "Staff")


def match(db, inquiry, actor):
    result = match_products(SimpleNamespace(inquiry_id=inquiry.id, requirement_text=inquiry.content,
                                            limit=4), current_user=actor, db=db)
    assert result[0].model_number == "FB-42"


@pytest.mark.parametrize("stage", ["FOLLOW_UP", "REPLIED", "CLOSED", "REPLY_DRAFTED"])
def test_repeat_work_does_not_rewind(store, stage):
    db, _ = store
    actor = db.scalar(select(User))
    original = datetime(2025, 7, 1, 12, 30) if stage != "REPLY_DRAFTED" else None
    inquiry = Inquiry(content="Please quote 500 pcs of FB-42.", status=stage,
                      owner_id=actor.id, first_response_at=original)
    db.add(inquiry)
    db.commit()
    match(db, inquiry, actor)
    assert db.get(Inquiry, inquiry.id, populate_existing=True).status == stage
    analyze_existing_inquiry(inquiry.id, current_user=actor, db=db)
    assert db.get(Inquiry, inquiry.id, populate_existing=True).status == stage
    draft(db, inquiry)
    draft(db, inquiry)
    db.refresh(inquiry)
    assert inquiry.status == stage and inquiry.first_response_at == original
    assert db.query(FollowUpTask).count() == (1 if stage == "REPLY_DRAFTED" else 0)


def test_fresh_work_advances_once(store):
    db, _ = store
    actor = db.scalar(select(User))
    inquiry = Inquiry(content="Please quote 200 pcs of FB-42.", owner_id=actor.id)
    db.add(inquiry)
    db.commit()
    analyze_existing_inquiry(inquiry.id, current_user=actor, db=db)
    assert inquiry.status == "ANALYZED"
    match(db, inquiry, actor)
    assert inquiry.status == "PRODUCT_MATCHED"
    analyze_existing_inquiry(inquiry.id, current_user=actor, db=db)
    assert inquiry.status == "PRODUCT_MATCHED"
    draft(db, inquiry)
    assert inquiry.status == "REPLY_DRAFTED" and db.query(FollowUpTask).count() == 1


def test_late_match_preserves_another_users_change(store):
    db, make = store
    actor = db.scalar(select(User))
    inquiry = Inquiry(content="Quote 200 pcs of FB-42.", owner_id=actor.id)
    db.add(inquiry)
    db.commit()
    with make() as other:
        other.get(Inquiry, inquiry.id).status = "CLOSED"
        other.commit()
    assert inquiry.status == "NEW"
    match(db, inquiry, actor)
    db.refresh(inquiry)
    assert inquiry.status == "CLOSED"
    assert inquiry.matched_products != "[]"
