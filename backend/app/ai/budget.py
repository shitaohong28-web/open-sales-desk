"""Opt-in inference. Count attempted external calls, never guess a bill."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from ..database import DATABASE_DIR

MODEL = os.getenv("OPENAI_MODEL", "").strip()
INPUT_BYTES = 32000
OUTPUT_CAP = 1800
LEDGER = DATABASE_DIR / "external-calls.sqlite3"


class BudgetError(RuntimeError):
    pass


def mock() -> bool:
    return os.getenv("MOCK_AI","true").strip().lower() in {"true","1","yes","on"}


def allowance() -> int:
    try:
        cap = int(os.getenv("SALES_AI_DAILY_CALLS", "0"))
    except ValueError:
        return 0
    return cap if 1 <= cap <= 10000 else 0


def cycle():
    return datetime.now(timezone.utc).date().isoformat()


def reason():
    if mock():
        return "本地模式"
    if os.getenv("SALES_AI_ENABLED") != "1" or not allowance():
        return "请显式开启外部模型并设置每日调用次数上限"
    if not MODEL or not all(os.getenv(k, "").strip() for k in ("OPENAI_API_KEY","OPENAI_PROJECT")):
        return "请在服务端配置模型、项目和凭据"
    return ""


def reserve(size: int):
    blocked = reason()
    if blocked or not 0 <= size <= INPUT_BYTES:
        raise BudgetError(blocked or "本次输入超过 32 KB，请缩短内容")
    try:
        with closing(sqlite3.connect(LEDGER, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS attempts(day TEXT PRIMARY KEY, calls INTEGER NOT NULL)")
            day = cycle()
            db.execute("INSERT OR IGNORE INTO attempts VALUES(?,0)", (day,))
            result = db.execute("UPDATE attempts SET calls=calls+1 WHERE day=? AND calls<?", (day,allowance()))
            if not result.rowcount:
                raise BudgetError("今日外部调用次数已用完")
    except sqlite3.Error as exc:
        raise BudgetError("无法确认调用次数，已阻止外部请求") from exc


def public_mode(admin=False):
    used = 0
    blocked = reason()
    if LEDGER.is_file():
        try:
            with closing(sqlite3.connect(LEDGER.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                row = db.execute("SELECT calls FROM attempts WHERE day=?", (cycle(),)).fetchone()
                used = row[0] if row else 0
        except sqlite3.Error:
            blocked = "无法确认调用次数"
    if not blocked and used >= allowance():
        blocked = "今日外部调用次数已用完"
    result = {"ai":"mock" if mock() else ("blocked" if blocked else "external"),
              "model": MODEL or "未配置", "email":"inbound", "demo":False}
    if admin:
        result.update(reason=blocked, used_calls=used, daily_calls=allowance())
    return result
