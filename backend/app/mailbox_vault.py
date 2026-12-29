"""Opt-in Windows user-scoped mailbox configuration for the loopback launcher.

There is deliberately no read-back route for passwords. Environment-based setups
continue to work in containers, on non-Windows hosts and in headless mode.
"""
import ctypes
from ctypes import wintypes
import imaplib
import json
import os
from pathlib import Path
import re
import ssl
import tempfile

from fastapi import HTTPException

SERVERS = {
    "google": "imap.gmail.com",
    "qq": "imap.qq.com",
    "163": "imap.163.com",
    "outlook": "outlook.office365.com",
}
_FIELDS = ("HOST", "USER", "PASSWORD", "PORT", "FOLDER", "SYNC_SECONDS", "AUTH_ID")
_path = None
_source = "off"


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _protect(data: bytes, encrypt: bool) -> bytes:
    if os.name != "nt":
        raise OSError("Windows only")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    op = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    op.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    op.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    input_blob = _Blob(len(data), buf)
    output = _Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN, CurrentUser scope, no machine-wide fallback.
        if not op(ctypes.byref(input_blob), None, None, None, None, 1, ctypes.byref(output)):
            raise OSError("Windows credential protection failed")
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(buf, 0, len(data))
        if output.data:
            ctypes.memset(output.data, 0, output.size)
            kernel.LocalFree(output.data)


def _values(data: dict) -> dict:
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("provider", "user", "password")):
        raise ValueError
    provider = data["provider"]
    user = data["user"].strip()
    password = data["password"].strip()
    interval = data.get("interval", 0)
    if provider == "google":
        password = password.replace(" ", "")
    if (provider not in SERVERS or len(user) > 180 or not user.isascii()
            or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", user)
            or not 5 <= len(password) <= 256 or not password.isprintable() or not password.isascii()
            or type(interval) is not int or interval not in (0, 300, 900, 3600)):
        raise ValueError
    return {"HOST": SERVERS[provider], "PORT": "993", "USER": user, "PASSWORD": password,
            "FOLDER": "INBOX", "SYNC_SECONDS": str(interval),
            "AUTH_ID": "mx.google.com" if provider == "google" else ""}


def _apply(values: dict):
    global _source
    for key in _FIELDS:
        os.environ["SALES_IMAP_" + key] = values.get(key, "")
    _source = "vault" if values else "off"


def initialize(directory: Path):
    global _path, _source
    if os.name != "nt" or os.getenv("SALES_DEMO") == "1":
        return
    if os.getenv("SALES_IMAP_PASSWORD") and _source != "vault":
        _source = "environment"
        return
    _path = directory.resolve() / "mailbox.dpapi"
    if _path.is_file():
        try:
            if _path.resolve() != _path or _path.stat().st_size > 16384:
                raise ValueError
            _apply(_values(json.loads(_protect(_path.read_bytes(), False))))
        except (OSError, TypeError, ValueError):
            _source = "locked"


def info() -> dict:
    return {"windows_setup": bool(_path and _source in ("vault", "off")),
            "managed": _source == "vault", "locked": _source == "locked"}


def _test(v: dict):
    client = None
    try:
        client = imaplib.IMAP4_SSL(v["HOST"], 993, ssl_context=ssl.create_default_context(), timeout=12)
        client.login(v["USER"], v["PASSWORD"])
        if client.select("INBOX", readonly=True)[0] != "OK":
            raise imaplib.IMAP4.error("Cannot read inbox")
    except (OSError, imaplib.IMAP4.error, ValueError, UnicodeError) as exc:
        raise HTTPException(422, "连接失败，请检查邮箱服务、IMAP 权限和应用专用密码。原连接保持不变。") from exc
    finally:
        if client:
            try:
                client.logout()
            except (OSError, imaplib.IMAP4.error):
                pass


def change(data: dict) -> dict:
    if not info()["windows_setup"] or os.getenv("SALES_DEMO") == "1":
        raise HTTPException(409, "当前环境不提供本机邮箱设置")
    if not isinstance(data, dict):
        raise HTTPException(422, "请检查邮箱设置")
    try:
        if _path.resolve() != _path:
            raise OSError("Unexpected mailbox storage path")
        if data == {"disconnect": True}:
            if _source == "vault":
                _path.unlink(missing_ok=True)
                _apply({})
            return {"connected": False}
        values = _values(data)
        _test(values)
        config = {k: data[k] for k in ("provider", "user", "password", "interval") if k in data}
        encrypted = _protect(json.dumps(config).encode("utf8"), True)
        with tempfile.NamedTemporaryFile(dir=_path.parent, suffix=".dpapi", delete=False) as file:
            name = file.name
            file.write(encrypted)
        try:
            os.replace(name, _path)
        finally:
            Path(name).unlink(missing_ok=True)
        _apply(values)
        return {"connected": True}
    except ValueError as exc:
        raise HTTPException(422, "请核对邮箱和应用专用密码格式") from exc
    except OSError as exc:
        raise HTTPException(503, "无法用当前 Windows 账户保存邮箱设置") from exc
