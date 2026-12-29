"""Isolated local setup, never contact any provider or use a real key."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import secrets
from types import SimpleNamespace

import openai
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import intake, mailbox_vault, workspace
from app.ai import budget, settings
from app.ai.analyzer import InquiryAnalyzer
from app.ai.client import AIServiceError, OpenAIClient
from app.ai.reply_generator import ReplyGenerator
from app.ai.usage import tracked_ai_call
from app.auth.jwt import create_access_token
from app.database import Base, get_db
from app.models import AuditLog, AIUsageLog
from tests.auth_helpers import seed_test_user

MODE = "/api/workspace/mode"
SETUP = "/api/workspace/ai/setup"
MAIL = "/api/workspace/intake/mail/setup"


def sample(**updates):
    return dict(dict(action="save", revision=settings.current().revision, project="proj_test",
                     model="test-model", api_key="sk-" + secrets.token_hex(16), daily_calls=2),
                **updates)


def apply(action, **extra):
    return settings.change(dict(action=action, revision=settings.current().revision, **extra))


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for k in ("OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_PROJECT", "SALES_AI_ENABLED", "SALES_AI_DAILY_CALLS"):
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("MOCK_AI", "true")
    monkeypatch.setenv("SALES_DEMO", "0")
    monkeypatch.setattr(budget, "LEDGER", tmp_path / "external-calls.sqlite3")
    monkeypatch.setattr(settings, "_active", settings.Config("windows"))
    monkeypatch.setattr(settings, "_path", tmp_path.resolve() / "model.dpapi")
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: pytest.fail("Unexpected provider call"))
    if os.name != "nt":
        # Keep authorization and request lifecycle covered on non-Windows CI.
        opaque = {}
        def mock_storage(data, encrypt):
            if encrypt:
                token = secrets.token_bytes(16)
                opaque[token] = data
                return token
            return opaque[data]
        monkeypatch.setattr(settings, "_protect", mock_storage)
        monkeypatch.setattr(mailbox_vault, "_protect", mock_storage)


@pytest.fixture()
def local(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, autoflush=False)
    app = FastAPI()
    app.include_router(workspace.router)
    app.include_router(intake.router)
    app.state.local = True

    @app.middleware("http")
    async def client_address(request, call_next):
        request.scope["client"] = ("127.0.0.1" if app.state.local else "192.0.2.12", 32001)
        return await call_next(request)

    def db_session():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_session
    headers = {}
    for role in ("ADMIN", "SALES_MANAGER", "SALES"):
        uid = seed_test_user(sessions, role, role)
        headers[role] = {"Authorization": "Bearer " + create_access_token(uid, 0)}
    with TestClient(app) as client:
        yield client, headers, sessions
    engine.dispose()


def test_config_authorization_and_deliberate_activation(local, tmp_path):
    c, headers, sessions = local
    value = sample()
    key = value["api_key"]
    assert c.post(SETUP, json=value).status_code == 401
    for role in ("SALES_MANAGER", "SALES"):
        assert c.post(SETUP, headers=headers[role], json=value).status_code == 403
        assert "ai_setup" not in c.get(MODE, headers=headers[role]).json()
    c.headers.update(headers["ADMIN"])
    c.app.state.local = False
    assert c.post(SETUP, json=value).status_code == 403
    c.app.state.local = True
    assert c.post(SETUP, content=key).status_code == 415
    invalid = c.post(SETUP, content=key, headers={"Content-Type":"application/json"})
    assert invalid.status_code == 422 and key not in invalid.text
    assert c.post(SETUP, json={"api_key": key * 150}).status_code == 413
    for change in ({"enabled":True}, {"daily_calls":True}, {"daily_calls":0},
                   {"daily_calls":10001}, {"model":key}, {"model":"test@invalid"},
                   {"project":key}, {"project":"bad"}, {"api_key":"bad"}):
        r = c.post(SETUP, json={**value, **change})
        assert r.status_code == 422 and key not in r.text
    saved = c.post(SETUP, json=value)
    assert saved.json() == {"recorded":True}
    stored = tmp_path / "model.dpapi"
    assert key.encode() not in stored.read_bytes() and key not in repr(settings.current())
    assert os.environ["OPENAI_API_KEY"] == ""
    public = c.get(MODE)
    assert key not in public.text and "api_key" not in public.text
    assert public.json()["ai"] == "mock" and public.json()["ai_setup"]["saved"]
    assert InquiryAnalyzer().mock_ai and ReplyGenerator().mock_ai
    revision = public.json()["ai_setup"]["revision"]
    assert c.post(SETUP, json=value).status_code == 409
    for consent in (False, 1, "yes"):
        assert c.post(SETUP, json=dict(action="enable", revision=revision, consent=consent)).status_code == 422
    assert c.post(SETUP, json=dict(action="enable", revision=revision, consent=True)).status_code == 200
    assert c.get(MODE).json()["ai"] == "external"
    assert not InquiryAnalyzer().mock_ai and not ReplyGenerator().mock_ai
    assert "proj_test" not in c.get(MODE, headers=headers["SALES"]).text
    revision = c.get(MODE).json()["ai_setup"]["revision"]
    assert c.post(SETUP, json=dict(action="disable", revision=revision)).status_code == 200
    assert c.get(MODE).json()["ai"] == "mock" and stored.exists()
    revision = c.get(MODE).json()["ai_setup"]["revision"]
    assert c.post(SETUP, json=dict(action="remove", revision=revision)).status_code == 200
    assert not stored.exists() and not c.get(MODE).json()["ai_setup"]["saved"]
    with sessions() as db:
        logs = db.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        assert [r.action for r in logs] == ["AI_SAVE", "AI_ENABLE", "AI_DISABLE", "AI_REMOVE"]
        assert all(key not in r.new_value and key not in r.old_value for r in logs)


def test_credentials_reach_only_requested_inference_and_budget_survives_pause(local, monkeypatch):
    c, headers, sessions = local
    value = sample()
    settings.change(value)
    apply("enable", consent=True)
    calls = []

    class FakeClient:
        def __init__(self, **kw):
            self.responses = self
            self.args = kw
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return None
        def create(self, **kw):
            calls.append((self.args, kw))
            if len(calls) == 2:
                raise ValueError("Must be redacted " + self.args["api_key"])
            return SimpleNamespace(output_text=json.dumps({"product":"Example"}))

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    with sessions() as db:
        result = tracked_ai_call(db, user_id=None, task_type="inquiry_analysis", request_value="test",
                                 operation=lambda: InquiryAnalyzer().analyze("Request for an example"))
        assert result["product"] == "Example"
        assert calls[0][0]["api_key"] == value["api_key"] and calls[0][0]["project"] == value["project"]
        assert calls[0][1]["model"] == "test-model" and calls[0][1]["store"] is False
        assert calls[0][0]["max_retries"] == 0 and calls[0][0]["base_url"] == "https://api.openai.com/v1"
        with pytest.raises(AIServiceError) as err:
            tracked_ai_call(db, user_id=None, task_type="reply_generation", request_value="test",
                            operation=lambda: ReplyGenerator().generate("Test", [], "follow_up", "en", "neutral"))
        assert value["api_key"] not in str(err.value) and err.value.__suppress_context__
        logs = db.scalars(select(AIUsageLog)).all()
        assert len(logs) == 2 and all(r.provider == "OPENAI" and r.model == "test-model" for r in logs)
        assert all(value["api_key"] not in r.error_message for r in logs)
    apply("disable")
    apply("enable", consent=True)
    status = c.get(MODE, headers=headers["ADMIN"]).json()
    assert status["ai"] == "blocked" and status["used_calls"] == 2
    with pytest.raises(AIServiceError, match="次数"):
        InquiryAnalyzer().analyze("Over limit")
    assert len(calls) == 2


def test_calls_pin_one_settings_revision_and_reservations_are_atomic():
    settings.change(sample(daily_calls=3))
    with settings.call_scope():
        assert budget.mock()
        apply("enable", consent=True)
        assert budget.mock()
    first = settings.current()
    apply("disable")
    with pytest.raises(budget.BudgetError):
        budget.reserve(1, first)
    active = apply("enable", consent=True)
    def claim(_):
        try:
            budget.reserve(1, active)
            return True
        except budget.BudgetError:
            return False
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(claim, range(12))) == 3
    assert budget.public_mode(True)["used_calls"] == 3
    settings.change(sample(daily_calls=5))
    assert budget.mock()


@pytest.mark.skipif(os.name != "nt", reason="Requires Windows current-user DPAPI")
def test_windows_reload_failed_write_and_locked_data(tmp_path, monkeypatch):
    value = sample()
    settings.change(value)
    apply("enable", consent=True)
    settings.initialize(tmp_path)
    original = settings.current()
    assert original.enabled and original.api_key == value["api_key"]
    def fail(*args):
        raise OSError("mock storage failure")
    monkeypatch.setattr(settings, "_protect", fail)
    with pytest.raises(HTTPException) as err:
        apply("disable")
    assert err.value.status_code == 503 and settings.current() == original
    settings.initialize(tmp_path)
    assert budget.mock() and budget.public_mode(True)["ai_setup"]["source"] == "locked"
    with pytest.raises(HTTPException):
        settings.change(sample())


def test_environment_and_demo_take_precedence(tmp_path, monkeypatch):
    settings.change(sample())
    apply("enable", consent=True)
    monkeypatch.setenv("OPENAI_MODEL", "server-test")
    settings.initialize(tmp_path)
    assert budget.mock() and budget.public_mode(True)["ai_setup"]["source"] == "environment"
    with pytest.raises(HTTPException):
        settings.change(sample())
    monkeypatch.setenv("OPENAI_API_KEY", secrets.token_urlsafe(22))
    monkeypatch.setenv("OPENAI_PROJECT", "proj_env")
    monkeypatch.setenv("MOCK_AI", "false")
    monkeypatch.setenv("SALES_AI_ENABLED", "1")
    monkeypatch.setenv("SALES_AI_DAILY_CALLS", "8")
    settings.initialize(tmp_path)
    assert budget.public_mode(True)["ai"] == "external"
    assert settings.current().model == "server-test"
    monkeypatch.setenv("SALES_DEMO", "1")
    settings.initialize(tmp_path)
    assert budget.mock()


@pytest.mark.skipif(os.name != "nt",reason="Windows user vault")
def test_server_disables_previously_authorized_desktop(tmp_path,monkeypatch):
    settings.change(sample())
    apply("enable",consent=True)
    settings.initialize(tmp_path)
    assert not budget.mock()
    monkeypatch.setenv("SALES_AI_ENABLED","0")
    monkeypatch.setenv("MOCK_AI","true")
    settings.initialize(tmp_path)
    assert budget.mock() and settings.current().source=="environment"
    with pytest.raises(HTTPException):
        settings.change(sample())


def test_mail_does_not_enable_external_models(local, tmp_path, monkeypatch):
    c, headers, _ = local
    monkeypatch.setattr(mailbox_vault, "_path", tmp_path.resolve() / "mailbox.dpapi")
    monkeypatch.setattr(mailbox_vault, "_source", "off")
    for name in mailbox_vault._FIELDS:
        monkeypatch.setenv("SALES_IMAP_" + name, "")
    checked = []
    monkeypatch.setattr(mailbox_vault, "_test", lambda v: checked.append(v["HOST"]))
    payload = dict(user="buyer@example.test", provider="google", interval=300, password=secrets.token_hex(8))
    assert c.post(MAIL, json=payload, headers=headers["SALES_MANAGER"]).status_code == 403
    c.headers.update(headers["ADMIN"])
    assert c.post(MAIL, json=payload).json() == {"connected":True}
    assert checked == ["imap.gmail.com"]
    status = c.get("/api/workspace/intake/status")
    assert payload["password"] not in status.text and status.json()["interval"] == 300
    assert budget.mock() and not budget.public_mode(True)["ai_setup"]["saved"]
    settings.change(sample())
    apply("enable", consent=True)
    assert c.post(MAIL, json={"disconnect":True}).json() == {"connected":False}
    assert not budget.mock() and not intake.mail_enabled()
