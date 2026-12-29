"""One immutable inference configuration per call. Only the desktop launcher
can opt into Windows user-scoped storage. Never put a UI key in os.environ.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading

from fastapi import HTTPException

from ..mailbox_vault import _protect


@dataclass(frozen=True)
class Config:
    source: str
    model: str = ""
    project: str = field(default="", repr=False)
    api_key: str = field(default="", repr=False)
    daily_calls: int = 0
    enabled: bool = False
    revision: str = field(default_factory=lambda: secrets.token_urlsafe(16))

    def admin_info(self):
        result = {"source": self.source}
        if self.source == "windows":
            result.update(saved=bool(self.api_key), revision=self.revision,
                          project=self.project, enabled=self.enabled)
        return result


_lock = threading.RLock()
_path: Path | None = None
_active: Config | None = None
_pinned = ContextVar("sales_model", default=None)


def _environment():
    external = os.getenv("MOCK_AI", "true").strip().lower() in {"false", "0", "no", "off"}
    project = os.getenv("OPENAI_PROJECT", "").strip()
    key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "").strip()
    try:
        calls = int(os.getenv("SALES_AI_DAILY_CALLS", "").strip() or "0")
    except ValueError:
        calls = -1
    enabled = os.getenv("SALES_AI_ENABLED") == "1"
    # A server-side off switch must win over previously saved desktop consent.
    controlled = bool(os.getenv("SALES_AI_ENABLED", "").strip())
    source = "environment" if (external or controlled or key or project or model or calls) else "server"
    if "sk-" in model.lower() or key and key in model:
        model = ""
    return Config(source, model, project, key, calls if 1 <= calls <= 10000 else 0,
                  external and enabled, revision="")


def _validated(data) -> Config:
    if not isinstance(data, dict) or set(data) != {"model", "project", "api_key", "daily_calls", "enabled"}:
        raise ValueError
    if not all(isinstance(data[k], str) for k in ("project", "model", "api_key")):
        raise ValueError
    project, model, key = (data[k].strip() for k in ("project", "model", "api_key"))
    calls = data["daily_calls"]
    if (not re.fullmatch(r"proj_[A-Za-z0-9_-]{1,120}", project)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]{0,119}", model)
            or "sk-" in (model + project).lower()
            or not re.fullmatch(r"sk-[A-Za-z0-9_-]{12,500}", key)
            or type(calls) is not int or not 1 <= calls <= 10000
            or type(data["enabled"]) is not bool):
        raise ValueError
    return Config("windows", model, project, key, calls, data["enabled"])


def initialize(directory: Path):
    """Only invoked for the loopback application. Existing server settings win."""
    global _path, _active
    with _lock:
        _path, _active = None, _environment()
        if os.getenv("SALES_DEMO") == "1":
            _active = Config("server")
        if os.name != "nt" or os.getenv("SALES_DEMO") == "1" or _active.source == "environment":
            return
        _path = directory.resolve() / "model.dpapi"
        try:
            if _path.resolve() != _path or _path.is_symlink():
                raise ValueError
            if _path.exists():
                if not _path.is_file() or _path.stat().st_size > 16384:
                    raise ValueError
                _active = _validated(json.loads(_protect(_path.read_bytes(), False)))
            else:
                _active = Config("windows")
        except (OSError, TypeError, ValueError, RecursionError):
            _active = Config("locked")


def current() -> Config:
    with _lock:
        return _pinned.get() or _active or _environment()


@contextmanager
def call_scope():
    token = _pinned.set(current())
    try:
        yield
    finally:
        _pinned.reset(token)


def still_current(config: Config) -> bool:
    with _lock:
        return config == (_active or _environment())


def _persist(path: Path, config: Config):
    if path.resolve() != path or path.is_symlink():
        raise OSError
    if not config.api_key:
        path.unlink(missing_ok=True)
        return
    fields = {k: getattr(config, k) for k in ("project", "model", "api_key", "daily_calls", "enabled")}
    encrypted = _protect(json.dumps(fields).encode("utf8"), True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".dpapi", delete=False) as f:
            temp = Path(f.name)
            f.write(encrypted)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def change(payload) -> Config:
    global _active
    with _lock:
        if (_path is None or not _active or _active.source != "windows"
                or os.getenv("SALES_DEMO") == "1"):
            raise HTTPException(409, "当前设置由服务端管理或本机无法解密。")
        if not isinstance(payload, dict) or payload.get("revision") != _active.revision:
            raise HTTPException(409, "设置已更新，请刷新后重试。")
        fields = payload.copy()
        del fields["revision"]
        action = fields.pop("action", "")
        if action == "save" and "enabled" not in fields:
            try:
                new = _validated({**fields, "enabled": False})
            except ValueError:
                raise HTTPException(422, "请核对项目 ID、模型 ID、API 密钥和每日上限。") from None
        elif action == "enable" and set(fields) == {"consent"} and fields["consent"] is True and _active.api_key:
            new = replace(_active, enabled=True, revision=secrets.token_urlsafe(16))
        elif action == "disable" and not fields and _active.api_key:
            new = replace(_active, enabled=False, revision=secrets.token_urlsafe(16))
        elif action == "remove" and not fields:
            new = Config("windows")
        else:
            raise HTTPException(422, "请先保存配置，再按提示确认操作。")
        try:
            _persist(_path, new)
        except OSError:
            raise HTTPException(503, "写入本机加密设置失败，原配置保持不变。") from None
        _active = new
        return new
