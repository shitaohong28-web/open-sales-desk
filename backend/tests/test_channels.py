"""Channel integration using temporary databases and synthetic customer mail."""
from email.message import EmailMessage
import os
import secrets

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import intake
from app.auth.jwt import create_access_token
from app.database import Base, get_db
from app.inbound_mail import Incoming, MailError
from app.intake_store import IntakeCursor, IntakeRecord
from app.models import Customer, Inquiry
from tests.auth_helpers import seed_test_user

BASE = "/api/workspace/intake"
NUMBER = "01234567-89ab-4cde-8f01-23456789abcd"
WEB = dict(inquiry_id=NUMBER, name="A User", email="buyer@example.test",
           message="Please send a quote", company="Example", quantity="250")


@pytest.fixture(scope="module")
def clients(tmp_path_factory):
    folder = tmp_path_factory.mktemp("intake")
    engine = create_engine(f"sqlite:///{folder / 'test.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, autoflush=False)
    server = FastAPI()
    server.include_router(intake.router)

    def session():
        with sessions() as db:
            yield db

    server.dependency_overrides[get_db] = session
    people = {}
    old = os.environ.get("JWT_SECRET_KEY")
    os.environ["JWT_SECRET_KEY"] = secrets.token_urlsafe(55)
    for role in ("ADMIN", "SALES_MANAGER", "SALES"):
        uid = seed_test_user(sessions, role, role)
        people[role] = TestClient(server, headers={"Authorization": "Bearer " + create_access_token(uid, 0)})
    yield people, sessions
    for client in people.values():
        client.close()
    if old is not None:
        os.environ["JWT_SECRET_KEY"] = old
    else:
        os.environ.pop("JWT_SECRET_KEY", None)
    engine.dispose()


def eml(data, sender="recipient@example.test", subject="RFQ", mail_id="<a@example.test>", ref=""):
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    msg["Message-ID"] = mail_id
    if ref:
        msg["In-Reply-To"] = ref
    msg.set_content(data)
    return ("files", ("request.eml", msg.as_bytes(), "message/rfc822"))


def test_hook_has_no_public_data_and_respects_replays(clients, monkeypatch):
    people, sessions = clients
    owner, salesperson = people["ADMIN"], people["SALES"]
    key = secrets.token_urlsafe(36)
    headers = {"X-Sales-Key": key}
    monkeypatch.setenv("SALES_WEBSITE_KEY", key)
    monkeypatch.setenv("SALES_DEMO", "1")
    assert owner.post(BASE+"/website", json=WEB, headers=headers).status_code == 404
    monkeypatch.setenv("SALES_DEMO", "0")
    assert owner.post(BASE+"/website", json=WEB).status_code == 403
    r = owner.post(BASE+"/website", json=WEB, headers=headers)
    assert r.status_code == 200 and set(r.json()) == {"received", "reference", "duplicate"}
    assert not r.json()["duplicate"]
    assert owner.post(BASE+"/website", json=WEB, headers=headers).json()["duplicate"]
    assert owner.post(BASE+"/website", json=dict(WEB, quantity="550"), headers=headers).status_code == 409
    form = eml("Name: A User\nEmail: buyer@example.test\nMessage: Please send a quote\n"
               "Quantity: 250\nCompany: Example\nInquiry_ID: "+NUMBER,
               "notice@formsubmit.co", "New Website Inquiry - Example - "+NUMBER, "<form@example.test>")
    assert owner.post(BASE+"/eml", files=[form]).json()["duplicate"] == 1
    with sessions() as db:
        items = db.scalars(select(Inquiry).where(Inquiry.source == "website")).all()
        assert len(items) == 1
        iid = items[0].id
        assert owner.get(BASE+f"/history/{iid}").status_code == 200
        assert salesperson.get(BASE+f"/history/{iid}").status_code == 404
    assert salesperson.get(BASE+"/counts").json()["website"] == 0
    assert owner.get(BASE+"/counts").json()["website"] == 1
    assert salesperson.get(BASE+"/records").status_code == 403
    assert salesperson.get(BASE+"/status").status_code == 403
    assert people["SALES_MANAGER"].post(BASE+"/mail/sync").status_code == 403


def test_eml_batch_and_review(clients):
    people, sessions = clients
    manager, sales = people["SALES_MANAGER"], people["SALES"]
    first = eml("Please send your price list.")
    reply = eml("Yes, 200", subject="Re: Specs", mail_id="<b@example.test>", ref="<a@example.test>")
    pending = eml("Here it is", subject="More", mail_id="<c@example.test>")
    ignored = eml("Newsletter", subject="Automatic reply", mail_id="<auto@example.test>")
    assert sales.post(BASE+"/eml", files=[first]).status_code == 403
    assert manager.post(BASE+"/eml", files=[first]*21).status_code == 422
    assert manager.post(BASE+"/eml", files=[("files", ("doc.txt", b"hello"))]).status_code == 422
    result = manager.post(BASE+"/eml", files=[first,reply,pending,ignored]).json()
    assert result == {"accepted":2, "review":1, "duplicate":0, "ignored":1, "invalid":0}
    assert manager.post(BASE+"/eml", files=[first,reply,pending]).json()["duplicate"] == 3
    rows = manager.get(BASE+"/records").json()["items"]
    record = next(r for r in rows if r["subject"] == "More")
    path = BASE+"/records/"+str(record["id"])
    options = manager.post(path+"/matches", json={}).json()
    assert len(options) == 1
    iid = options[0]["id"]
    assert len(manager.get(BASE+"/history/"+str(iid)).json()) == 2
    assert manager.post(path, json={"decision":"link","inquiry_id":iid}).status_code == 200
    assert manager.post(path, json={"decision":"accept"}).status_code == 409
    assert len(manager.get(BASE+"/history/"+str(iid)).json()) == 3
    with sessions() as db:
        assert db.scalar(select(Customer).where(Customer.email == "recipient@example.test"))


def test_unverified_form_requires_manual_address(clients):
    people, _ = clients
    admin = people["ADMIN"]
    file = eml("Name: Client\nEmail: contact@example.test\nMessage: Please send pricing",
               "notice@formsubmit.co", "Website", "<new-form@example.test>")
    assert admin.post(BASE+"/eml", files=[file]).json()["review"] == 1
    rows = admin.get(BASE+"/records").json()["items"]
    row = next(r for r in rows if r["subject"] == "Website")
    assert row["requires_identity"]
    path = BASE+"/records/"+str(row["id"])
    assert admin.post(path, json={"decision":"accept"}).status_code in (409,422)
    assert admin.post(path, json={"decision":"accept","corrected_email":"contact@example.test"}).status_code == 200


def test_incremental_mail_recovers_and_matches_short_reply(clients,monkeypatch):
    people, sessions = clients
    owner = people["ADMIN"]
    for k, v in {"SALES_IMAP_USER":"work@example.test", "SALES_IMAP_HOST":"imap.example.test",
                 "SALES_IMAP_PASSWORD":secrets.token_urlsafe(20), "SALES_DEMO":"0"}.items():
        monkeypatch.setenv(k,v)
    requests = []
    messages = [
        Incoming(channel="email", email="team@example.test", external_id="r10", message_id="<r10>",
                 message="Quote", disposition="accept"),
        Incoming(channel="email", email="team@example.test", external_id="r11", message_id="<r11>",
                 message="Yes", disposition="review",reason="往来邮件待关联",reply_reference="<r10>"),
        Incoming(channel="email", email="unknown@example.test",external_id="r12",
                 subject="Weekly schedule",message="Hi",disposition="review"),
    ]
    def fetch(last, validity, limit):
        requests.append((last,validity))
        if len(requests)==1:
            raise MailError("unavailable")
        extra = []
        if len(requests) == 2:
            extra = [Incoming(channel="email", email="bad",external_id="r13",message="quote",disposition="accept")]
        return {"messages":messages + extra,"last_uid":13,"uidvalidity":"42","has_more":False,"skipped":0}
    monkeypatch.setattr(intake.mail,"fetch_imap",fetch)
    assert owner.post(BASE+"/mail/sync").status_code == 503
    r = owner.post(BASE+"/mail/sync").json()
    assert r["accepted"] == 2 and r["invalid"] == 1 and r["ignored"] == 1
    assert owner.post(BASE+"/mail/sync").json()["duplicate"] == 2
    assert requests == [(0,""),(0,""),(0,"")]
    with sessions() as db:
        assert db.get(IntakeCursor,intake.account_key()).last_uid == 13
        assert len(set(db.scalars(select(IntakeRecord.inquiry_id).join(Inquiry).join(Customer)
            .where(Customer.email == "team@example.test")).all())) == 1


def test_snapshot_integrity_does_not_advance_failed_cursor(clients,monkeypatch):
    people, sessions = clients
    admin = people["ADMIN"]
    item = Incoming(channel="website", email="invalid",external_id="snap-1",message="quote",disposition="accept")
    def read():
        return {"date":"2026-01-01","hash":"f"*64,"items":[item],"ignored":4}
    monkeypatch.setattr(intake,"_snapshot",read)
    assert admin.post(BASE+"/snapshot/sync").json()["invalid"] == 1
    item.email = "web@example.test"
    assert admin.post(BASE+"/snapshot/sync").json()["accepted"] == 1
    assert admin.post(BASE+"/snapshot/sync").json()["unchanged"]
    with sessions() as db:
        assert db.get(IntakeCursor,"snapshot").validity == "f"*64
