"""Read-only channel imports, duplicate handling and manager review."""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import threading
from contextlib import asynccontextmanager
from .time_utils import utc_now
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Literal, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import inbound_mail as mail, mailbox_vault
from .auth import get_current_user, require_role
from .database import SessionLocal, get_db
from .intake_store import (
    IntakeCursor, IntakeRecord, describe, ingest, lock_writer, review, signature,
)
from .models import Customer, Inquiry, User

router = APIRouter(prefix="/api/workspace/intake", tags=["intake"])
team = require_role("ADMIN", "SALES_MANAGER")
admin = require_role("ADMIN")
_sync_lock = threading.Lock()
_snapshot: Optional[Callable] = None


def register_snapshot(reader: Callable):
    global _snapshot
    _snapshot = reader


def demo() -> bool:
    return os.getenv("SALES_DEMO") == "1"


def account_key() -> str:
    return signature("imap", *(os.getenv("SALES_IMAP_" + field, "").strip()
        for field in ("HOST", "PORT", "USER", "FOLDER")))


def poll_interval() -> int:
    value = os.getenv("SALES_IMAP_SYNC_SECONDS", "0")
    if not value.isdigit() or len(value) > 6 or not int(value) or demo():
        return 0
    return max(60, min(86400, int(value)))


def mail_enabled() -> bool:
    return not demo() and mail.imap_status()["configured"]


def hook_secret() -> str:
    if demo():
        return ""
    key = os.getenv("SALES_WEBSITE_KEY", "").strip()
    return key if len(key) >= 32 and key.isascii() else ""


def count_sources(db: Session, actor: User) -> dict:
    stmt = select(Inquiry.source, func.count(Inquiry.id))
    if actor.role == "SALES":
        stmt = stmt.where(Inquiry.owner_id == actor.id)
    counts = dict(db.execute(stmt.group_by(Inquiry.source)).all())
    return {
        "all": sum(counts.values()),
        "website": counts.get("website", 0),
        "email": counts.get("email", 0),
        "manual": counts.get("manual", 0),
    }


@router.get("/counts")
def counts(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return count_sources(db, actor)


@router.get("/status")
def status(actor: User = Depends(team), db: Session = Depends(get_db)):
    cursor = db.get(IntakeCursor, account_key())
    snapshot = db.get(IntakeCursor, "snapshot")
    return {
        **(mailbox_vault.info() if actor.role == "ADMIN" and not demo() else {}),
        "counts": count_sources(db, actor),
        "review": db.scalar(select(func.count(IntakeRecord.id)).where(IntakeRecord.state == "review")),
        "imap": mail_enabled(), "interval": poll_interval() if mail_enabled() else 0,
        "last_mail": cursor.checked_at.isoformat() + "Z" if cursor else "",
        "mail_result": cursor.outcome if cursor else "",
        "webhook": bool(hook_secret()), "demo": demo(),
        "snapshot": bool(_snapshot and not demo()),
        "last_snapshot": snapshot.checked_at.isoformat() + "Z" if snapshot else "",
        "snapshot_result": snapshot.outcome if snapshot else "",
        "can_sync": actor.role == "ADMIN", "folder": mail.imap_status()["folder"] if mail_enabled() else "",
    }


@router.get("/records")
def records(state: Literal["accepted", "review"] = "review",
            offset: int = Query(default=0, ge=0),
            actor: User = Depends(team), db: Session = Depends(get_db)):
    rows = db.scalars(select(IntakeRecord).where(IntakeRecord.state == state)
                      .order_by(IntakeRecord.arrived_at.desc(), IntakeRecord.id.desc())
                      .offset(offset).limit(21)).all()
    return {"items": [describe(r) for r in rows[:20]], "more": len(rows) > 20}


@router.get("/history/{inquiry_id}")
def history(inquiry_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = db.get(Inquiry, inquiry_id)
    if not case or (actor.role == "SALES" and case.owner_id != actor.id):
        raise HTTPException(404, "询盘不存在")
    return [describe(r) for r in db.scalars(
        select(IntakeRecord).where(IntakeRecord.state == "accepted",
                                    IntakeRecord.inquiry_id == case.id)
        .order_by(IntakeRecord.arrived_at.desc(), IntakeRecord.id.desc()).limit(100)
    )]


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    corrected_email: Optional[str] = Field(default=None, max_length=180)


@router.post("/records/{record_id}/matches")
def matches(record_id: int, request: Identity, actor: User = Depends(team),
            db: Session = Depends(get_db)):
    record = db.get(IntakeRecord, record_id)
    if not record or record.state != "review":
        raise HTTPException(404, "记录不存在或已处理")
    details = describe(record)
    email = request.corrected_email if details.get("requires_identity") else details["email"]
    if not email:
        return []
    found = db.scalars(select(Inquiry).join(Customer, Customer.id == Inquiry.customer_id)
        .where(func.lower(Customer.email) == email.strip().lower())
        .order_by(Inquiry.created_at.desc(), Inquiry.id.desc()).limit(100))
    return [{"id": row.id, "title": " ".join(row.content.split())[:70],
             "created_at": row.created_at.isoformat() + "Z"} for row in found]


class ReviewInput(Identity):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accept", "link", "ignore"]
    inquiry_id: Optional[int] = Field(default=None, gt=0, strict=True)


@router.post("/records/{record_id}")
def decide(record_id: int, request: ReviewInput, actor: User = Depends(team),
           db: Session = Depends(get_db)):
    try:
        result = review(db, record_id, actor, request.decision, request.inquiry_id, request.corrected_email)
        db.commit()
        return describe(result)
    except (IntegrityError, ValueError) as exc:
        db.rollback()
        raise HTTPException(409, "无法处理记录，请核对客户与编号后刷新。") from exc


class WebsitePost(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    inquiry_id: str = Field(min_length=1, max_length=144, pattern=r"^[\w:./-]+$")
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    company: str = Field(default="", max_length=180)
    country: str = Field(default="", max_length=100)
    message: str = Field(min_length=1, max_length=5000)
    categories: str = Field(default="", max_length=1000)
    models: str = Field(default="", max_length=3000)
    quantity: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=120)


def verify_hook(x_sales_key: str = Header(default="")) -> None:
    secret = hook_secret()
    if not secret:
        raise HTTPException(404, "未启用官网推送")
    if not hmac.compare_digest(secret.encode(), x_sales_key.encode()):
        raise HTTPException(403, "来源校验失败")


@router.post("/website", dependencies=[Depends(verify_hook)])
def website(payload: WebsitePost, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude={"inquiry_id"})
    item = mail.Incoming(channel="website", external_id=payload.inquiry_id.lower(),
                         disposition="accept", reason="官网服务端提交", **data)
    try:
        action, _ = ingest(db, item, "webhook")
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, "请检查客户邮箱及询盘内容") from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "重复提交，请核对编号") from exc
    # Never return data about an existing customer to the submitting website.
    return {"received": True, "duplicate": action == "duplicate", "reference": payload.inquiry_id}


def batch(db: Session, items: list[mail.Incoming], method: str,
          actor: Optional[User], skipped: int = 0) -> dict:
    result = {"accepted": 0, "review": 0, "duplicate": 0, "ignored": skipped, "invalid": 0}
    lock_writer(db)
    for item in items:
        try:
            with db.begin_nested():
                action, _ = ingest(db, item, method, actor)
                db.flush()
            result[action] += 1
        except (ValueError, IntegrityError):
            result["invalid"] += 1
    return result


@router.post("/eml")
async def eml(files: list[UploadFile] = File(...), actor: User = Depends(team),
              db: Session = Depends(get_db)):
    if not 1 <= len(files) <= 20:
        raise HTTPException(422, "每次限导入 1 至 20 封原始邮件")
    messages = []
    total = 0
    skipped = 0
    for file in files:
        if Path(file.filename or "").suffix.lower() != ".eml":
            raise HTTPException(422, "请选择 .eml 原始邮件")
        raw = await file.read(mail.MAX_BYTES + 1)
        total += len(raw)
        if len(raw) > mail.MAX_BYTES or total > mail.MAX_BATCH:
            raise HTTPException(413, "单封最大 2 MB，一次合计最大 12 MB")
        try:
            item = mail.parse_eml(raw, os.getenv("SALES_IMAP_USER", ""))
        except (ValueError, LookupError, RecursionError, UnicodeError, IndexError, TypeError):
            skipped += 1
            continue
        # Uploaded files are supplied by a person. Embedded authentication headers
        # cannot authenticate a website notification in an arbitrary file.
        if item.channel == "website" and item.disposition != "ignore":
            item.requires_identity = True
            item.disposition, item.reason = "review", "导入的官网邮件，请核实客户邮箱"
        messages.append(item)
    result = batch(db, messages, "eml", actor, skipped)
    db.commit()
    return result


def _outcome(r: dict) -> str:
    return (f"入库 {r['accepted']} · 待核对 {r['review']} · 重复 {r['duplicate']}"
            f" · 跳过 {r['ignored'] + r['invalid']}")


def pull_mail(db: Session, actor: Optional[User]) -> dict:
    if not mail_enabled():
        raise HTTPException(409, "未启用只读邮箱连接，可直接导入 .eml 文件。")
    if not _sync_lock.acquire(blocking=False):
        raise HTTPException(409, "上一次读取仍在进行中")
    try:
        key = account_key()
        prev = db.get(IntakeCursor, key)
        last_uid, old_validity = (prev.last_uid, prev.validity) if prev else (0, "")
        try:
            incoming = mail.fetch_imap(last_uid, old_validity, 50)
        except mail.MailError as exc:
            prev = prev or IntakeCursor(account=key)
            prev.checked_at = utc_now()
            prev.outcome = "读取失败，未移动游标，请核对连接"
            db.add(prev)
            db.commit()
            raise HTTPException(503, "未能连接收件服务器，未移动游标") from exc
        # A reply may quote an earlier message within the same batch.
        selected = []
        known = set()
        skipped = incoming["skipped"]
        interest = re.compile(
            r"inquir|enquir|quot|catalog|price|products?|sourcing|purchas|order|samples?|"
            r"distribut|oem|odm|\bmoq\b|\brfq\b|询价|询盘|报价|产品|采购|订单|样品|目录", re.I
        )
        for item in incoming["messages"]:
            uncertain = (item.disposition == "review" and item.channel == "email"
                         and not item.requires_identity)
            if uncertain:
                ref = item.reply_reference
                parent = ref and (ref in known or db.scalar(select(IntakeRecord.id).where(
                    IntakeRecord.mail_key == signature("message", ref))))
                if not parent and not interest.search(item.subject + "\n" + item.message[:1600]):
                    skipped += 1
                    continue
            selected.append(item)
            if item.message_id:
                known.add(item.message_id)
        lock_writer(db)
        latest = db.get(IntakeCursor, key, populate_existing=True)
        if latest and (latest.last_uid, latest.validity) != (last_uid, old_validity):
            raise HTTPException(409, "同步游标已更新，请重试")
        result = batch(db, selected, "imap", actor, skipped)
        cursor = latest or IntakeCursor(account=key)
        if not result["invalid"]:
            cursor.last_uid = incoming["last_uid"]
            cursor.validity = incoming["uidvalidity"]
        cursor.checked_at = utc_now()
        cursor.outcome = _outcome(result)
        if result["invalid"]:
            cursor.outcome += " · 有异常，保留原进度以供重试"
        elif incoming.get("skip_reasons"):
            cursor.outcome += " · " + "、".join(
                "%s %d" % (k, v) for k, v in incoming["skip_reasons"].items() if v)[:60]
        db.add(cursor)
        db.commit()
        return dict(result, has_more=incoming["has_more"], retry=bool(result["invalid"]),
                    skip_reasons=incoming.get("skip_reasons", {}))
    finally:
        _sync_lock.release()


@router.post("/mail/setup")
async def setup_mailbox(request: Request, actor: User = Depends(admin)):
    if demo() or not mailbox_vault.info()["windows_setup"]:
        raise HTTPException(404, "请在本机正式工作台连接邮箱")
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        raise HTTPException(403, "请从本机访问")
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
        raise HTTPException(415, "请选择正确的邮箱设置")
    body = await request.body()
    if len(body) > 4096:
        raise HTTPException(413, "设置内容过长")
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise HTTPException(422, "邮箱设置格式有误") from None
    def configure():
        if not _sync_lock.acquire(blocking=False):
            raise HTTPException(409, "当前正在同步邮箱，请稍后设置")
        try:
            return mailbox_vault.change(data)
        finally:
            _sync_lock.release()
    return await asyncio.to_thread(configure)


@router.post("/mail/sync")
def sync_mail(actor: User = Depends(admin), db: Session = Depends(get_db)):
    return pull_mail(db, actor)


def pull_snapshot(db: Session, actor: Optional[User]) -> dict:
    if not _snapshot or demo():
        raise HTTPException(409, "此工作台未连接本地官网备份")
    try:
        result = _snapshot()
    except (OSError, ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise HTTPException(503, "未找到通过完整性检查的官网快照") from exc
    lock_writer(db)
    cursor = db.get(IntakeCursor, "snapshot", populate_existing=True)
    if cursor and cursor.validity == result["hash"]:
        return {"accepted": 0, "review": 0, "duplicate": len(result["items"]),
                "ignored": result["ignored"], "invalid": 0, "unchanged": True}
    data = batch(db, result["items"], "snapshot", actor, result["ignored"])
    cursor = cursor or IntakeCursor(account="snapshot")
    cursor.validity = result["hash"] if not data["invalid"] else ""
    cursor.checked_at = utc_now()
    cursor.outcome = result["date"] + " · " + _outcome(data)
    if data["invalid"]:
        cursor.outcome += " · 有异常，稍后重试"
    db.add(cursor)
    db.commit()
    return data


@router.post("/snapshot/sync")
def sync_snapshot(actor: User = Depends(admin), db: Session = Depends(get_db)):
    return pull_snapshot(db, actor)


def background_run(source: str):
    with SessionLocal() as db:
        try:
            if source == "mail":
                pull_mail(db, None)
            else:
                pull_snapshot(db, None)
        except Exception:
            db.rollback()
            # Do not emit bodies, exception traces from providers or sender addresses.
            if source == "snapshot":
                cursor = db.get(IntakeCursor, "snapshot") or IntakeCursor(account="snapshot")
                cursor.checked_at = utc_now()
                cursor.outcome = "核验失败，保留上次导入结果"
                cursor.validity = ""
                db.add(cursor)
                db.commit()


async def _loop(source: str, seconds: int) -> None:
    while True:
        try:
            await asyncio.to_thread(background_run, source)
        except Exception:
            # Retry only on the next normal poll. Never interfere with the application.
            pass
        await asyncio.sleep(seconds)


async def _poll_mail():
    next_check = 0
    previous = None
    loop = asyncio.get_running_loop()
    while True:
        seconds = poll_interval()
        current = (account_key(), seconds)
        if current != previous:
            previous, next_check = current, 0
        if mail_enabled() and seconds and loop.time() >= next_check:
            try:
                await asyncio.to_thread(background_run, "mail")
            except Exception:
                pass
            next_check = loop.time() + seconds
        await asyncio.sleep(8)


@asynccontextmanager
async def workers():
    jobs = []
    if not demo():
        if _snapshot:
            jobs.append(asyncio.create_task(_loop("snapshot", 300)))
        if (mail_enabled() and poll_interval()) or mailbox_vault.info()["windows_setup"]:
            jobs.append(asyncio.create_task(_poll_mail()))
    try:
        yield
    finally:
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
