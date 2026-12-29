"""Local intake journal. No outbound side effects, model calls or credential storage."""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from .time_utils import utc_now
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .audit import record_audit
from .database import Base
from .inbound_mail import Incoming, is_relay
from .models import Customer, FollowUpTask, Inquiry, User


class IntakeRecord(Base):
    __tablename__ = "intake_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    mail_key: Mapped[str] = mapped_column(String(64), default="", index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(15), index=True)
    method: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(16), index=True)
    detail: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(180))
    inquiry_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("inquiries.id", ondelete="SET NULL"), index=True
    )
    arrived_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now,
                                                onupdate=utc_now)


class IntakeCursor(Base):
    __tablename__ = "intake_cursors"

    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_uid: Mapped[int] = mapped_column(Integer, default=0)
    validity: Mapped[str] = mapped_column(String(80), default="")
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    outcome: Mapped[str] = mapped_column(String(120), default="")


def signature(*parts: str) -> str:
    return sha256(json.dumps(parts, ensure_ascii=False).encode("utf8")).hexdigest()


def utc(value: str) -> datetime:
    if value:
        try:
            when = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return when.astimezone(timezone.utc).replace(tzinfo=None) if when.tzinfo else when
        except (ValueError, OverflowError):
            pass
    return utc_now()


def lock_writer(db: Session) -> None:
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        try:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            raise HTTPException(409, "当前有其他导入正在写入，请稍后再试。") from exc


def normalize(item: Incoming) -> None:
    for field, maxlen in {
        "subject": 400, "message": 32000, "company": 180, "phone": 120, "models": 3000,
        "quantity": 120, "country": 100, "name": 150, "received_at": 80, "reason": 160,
        "categories": 3000,
    }.items():
        value = str(getattr(item, field) or "").replace("\x00", "").strip()
        if len(value) > maxlen:
            if field == "message":
                item.disposition, item.reason = "review", "邮件过长，已保留前 32,000 字符，请与原件核对"
            value = value[:maxlen]
        setattr(item, field, value)
    item.email = item.email.strip().lower()
    if is_relay(item.email) or item.reason in {
        "发件人或正文待核实", "表单来源或客户身份待核实", "表单编号或回复地址不一致",
        "表单来源待核验", "表单编号缺失或无效", "邮件头重复", "导入的官网邮件，请核实来源",
    }:
        item.requires_identity = True
    if item.requires_identity:
        item.disposition = "review"
    if (item.email or not item.requires_identity) and not valid_email(item.email):
        raise ValueError("邮箱格式不正确")
    if item.channel == "website":
        item.external_id = item.external_id.strip().lower()
    if item.channel not in {"email", "website"} or not item.external_id or len(item.external_id) > 998:
        raise ValueError("缺少来源编号或编号过长")
    if len(item.message_id) > 998 or len(item.reply_reference) > 998:
        raise ValueError("邮件编号过长")
    if not (item.message or item.models or item.subject or item.quantity or item.categories):
        raise ValueError("缺少询盘内容")


def valid_email(email: str) -> bool:
    return len(email) <= 180 and bool(re.fullmatch(
        r"[^@\s<>,;:]{1,100}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}",
        email, re.I,
    ))


def last_contact_dates(db: Session, customer_ids: list[int]) -> dict[int, datetime]:
    """Use original arrival times for imported and linked messages, never import time."""
    return dict(db.execute(select(
        Inquiry.customer_id, func.max(func.coalesce(IntakeRecord.arrived_at, Inquiry.created_at)),
    ).outerjoin(
        IntakeRecord, (IntakeRecord.inquiry_id == Inquiry.id) & (IntakeRecord.state == "accepted"),
    ).where(Inquiry.customer_id.in_(customer_ids)).group_by(Inquiry.customer_id)).all())


def body_for(item: Incoming) -> str:
    return "\n".join(s for s in [
        item.subject if item.channel == "email" else "",
        item.message,
        "产品类别　" + item.categories if item.categories else "",
        "型号或需求　" + item.models if item.models else "",
        "数量　" + item.quantity if item.quantity else "",
        "电话 / WhatsApp　" + item.phone if item.phone else "",
    ] if s)


def contact(db: Session, item: Incoming) -> Customer:
    customer = db.scalar(select(Customer).where(func.lower(Customer.email) == item.email))
    if customer:
        return customer
    customer = Customer(
        email=item.email,
        company_name=(item.company or item.name or item.email)[:150],
        contact_name=item.name[:100],
        country=item.country[:80],
        status="新客户",
    )
    db.add(customer)
    db.flush()
    return customer


def _follow_up(db: Session, inquiry: Inquiry, actor: Optional[User]) -> None:
    if inquiry.status == "CLOSED" or not inquiry.first_response_at:
        return
    title = "客户后续来信待处理"
    pending = db.scalar(select(FollowUpTask).where(
        FollowUpTask.inquiry_id == inquiry.id, FollowUpTask.title == title,
        FollowUpTask.status.in_(("PENDING", "OVERDUE")),
    ).limit(1))
    if pending:
        pending.owner_id = inquiry.owner_id
        return
    task = FollowUpTask(
        inquiry_id=inquiry.id, owner_id=inquiry.owner_id, title=title,
        description="请查看原询盘中的后续来信并决定如何回复。", priority="MEDIUM",
        status="PENDING", due_date=utc_now() + timedelta(hours=24),
    )
    db.add(task)
    db.flush()
    record_audit(db, actor, "FOLLOW_UP_CREATE", "FOLLOW_UP", task.id,
                 after_data={"inquiry_id": inquiry.id, "owner_id": inquiry.owner_id})


def _resolve(db: Session, rec: IntakeRecord, item: Incoming, actor: Optional[User],
             parent: Optional[Inquiry] = None) -> None:
    if item.requires_identity or is_relay(item.email):
        raise HTTPException(422, "请先确认客户邮箱")
    if parent:
        if not parent.customer or parent.customer.email.strip().lower() != item.email:
            raise HTTPException(409, "来信和所选询盘的邮箱不一致，不能合并。")
        rec.inquiry_id = parent.id
        # A newer request may change quantity or SKU. Only reset derived suggestions.
        parent.analysis_result = None
        parent.matched_products = "[]"
        rec.reason = "已归入同一客户的原询盘"
        _follow_up(db, parent, actor)
    else:
        customer = contact(db, item)
        inquiry = Inquiry(
            customer_id=customer.id, content=body_for(item), source=item.channel,
            source_reference=rec.receipt, created_at=rec.arrived_at,
            sla_deadline=rec.arrived_at + timedelta(hours=24), status="NEW",
        )
        db.add(inquiry)
        db.flush()
        rec.inquiry_id = inquiry.id
        record_audit(db, actor, "INQUIRY_CREATE", "INQUIRY", inquiry.id,
                     after_data={"channel": item.channel, "method": rec.method,
                                 "customer_id": customer.id})
    rec.state = "accepted"


def review(db: Session, record_id: int, actor: User, decision: str,
           inquiry_id: Optional[int], corrected_email: Optional[str] = None) -> IntakeRecord:
    lock_writer(db)
    record = db.get(IntakeRecord, record_id, populate_existing=True)
    if not record:
        raise HTTPException(404, "记录不存在")
    if record.state != "review":
        raise HTTPException(409, "该记录已经处理，请刷新页面。")
    if decision == "ignore":
        record.state = "ignored"
        record.reason = "已由工作人员排除"
        # Retain a receipt to deduplicate future delivery, not a body of a discarded message.
        record.detail = "{}"
    else:
        detail = json.loads(record.detail)
        item = Incoming(**detail)
        if "requires_identity" not in detail:
            item.requires_identity = True
        normalize(item)
        if item.requires_identity:
            confirmed = (corrected_email or "").strip().lower()
            if not valid_email(confirmed) or is_relay(confirmed):
                raise HTTPException(422, "请确认有效的客户邮箱，不能使用中转站地址")
            item.email = confirmed
            item.requires_identity = False
        elif corrected_email is not None:
            raise HTTPException(422, "该记录无需修改身份，请使用原邮箱")
        parent = None
        if decision == "link":
            parent = db.get(Inquiry, inquiry_id) if inquiry_id else None
            if not parent:
                raise HTTPException(404, "目标询盘不存在")
        elif decision != "accept":
            raise HTTPException(422, "无效操作")
        _resolve(db, record, item, actor, parent)
        record.detail = json.dumps(asdict(item), ensure_ascii=False)
        if not parent:
            record.reason = "已由工作人员确认"
    record_audit(db, actor, "INTAKE_REVIEW", "INTAKE", record.id,
                 after_data={"action": decision, "inquiry_id": record.inquiry_id})
    return record


def _reply_target(db: Session, item: Incoming) -> Optional[Inquiry]:
    if not item.reply_reference or item.channel != "email":
        return None
    earlier = db.scalars(select(IntakeRecord).where(
        IntakeRecord.mail_key == signature("message", item.reply_reference),
        IntakeRecord.state == "accepted",
    )).all()
    if len(earlier) != 1 or not earlier[0].inquiry_id:
        return None
    inquiry = db.get(Inquiry, earlier[0].inquiry_id)
    if (inquiry and inquiry.status != "CLOSED" and inquiry.customer
            and inquiry.customer.email.lower() == item.email):
        return inquiry
    return None


def _comparison(item: Incoming) -> dict:
    def compact(value):
        return " ".join(value.casefold().split())

    values = {key: compact(getattr(item, key)) for key in (
        "name", "company", "country", "email", "message", "models", "quantity", "categories",
    )}
    values["phone"] = re.sub(r"[\s().-]", "", item.phone)
    if item.channel == "email":
        values["subject"] = compact(item.subject)
    return values


def ingest(db: Session, item: Incoming, method: str, actor: Optional[User] = None,
           *, parent: Optional[Inquiry] = None) -> tuple[str, Optional[IntakeRecord]]:
    """Caller owns the transaction. Never overwrite a different submission with the same ID."""
    if item.disposition == "ignore":
        return "ignored", None
    normalize(item)
    receipt = signature(item.channel, item.external_id.strip())
    mail_key = signature("message", item.message_id) if item.message_id else ""
    values = _comparison(item)
    fingerprint = signature(item.channel, json.dumps(values, sort_keys=True, ensure_ascii=False))
    lock_writer(db)
    old = db.scalar(select(IntakeRecord).where(IntakeRecord.receipt == receipt))
    if old is None and mail_key:
        old = db.scalar(select(IntakeRecord).where(IntakeRecord.mail_key == mail_key))
    if old:
        detail = json.loads(old.detail)
        previous = _comparison(Incoming(**detail)) if detail else {}
        compatible = (
            item.channel == old.channel == "website" and previous.get("email") == item.email
            and all(not value or not previous.get(key) or previous[key] == value
                    for key, value in values.items())
        )
        if old.fingerprint == fingerprint or previous == values or compatible:
            return "duplicate", old
        if method == "webhook":
            raise HTTPException(409, "该编号对应的内容不一致")
        receipt = signature(receipt, "conflict", fingerprint)
        prior = db.scalar(select(IntakeRecord).where(IntakeRecord.receipt == receipt))
        if prior:
            return "duplicate", prior
        parent = None
        item.disposition, item.reason = "review", "来源编号重复但内容不同，需人工核实"
        if previous.get("email") != item.email:
            item.requires_identity = True
    if not old and item.channel == "website" and item.external_id.startswith("legacy-"):
        comparison = utc(item.received_at)
        identical = db.scalar(select(IntakeRecord).where(
            IntakeRecord.fingerprint == fingerprint,
            IntakeRecord.arrived_at.between(comparison - timedelta(hours=24),
                                            comparison + timedelta(hours=24)),
        ))
        if identical:
            return "duplicate", identical
    if item.requires_identity:
        parent = None
    elif parent is None and not old and item.reason == "往来邮件待关联":
        parent = _reply_target(db, item)
    rec = IntakeRecord(
        receipt=receipt, mail_key=mail_key, fingerprint=fingerprint, channel=item.channel,
        method=method, state="review", reason=item.reason,
        detail=json.dumps(asdict(item), ensure_ascii=False), arrived_at=utc(item.received_at),
    )
    db.add(rec)
    if item.disposition == "accept" or parent:
        _resolve(db, rec, item, actor, parent)
    db.flush()
    record_audit(db, actor, "INTAKE_RECEIVE", "INTAKE", rec.id,
                 after_data={"channel": rec.channel, "method": rec.method,
                             "state": rec.state, "inquiry_id": rec.inquiry_id})
    return rec.state, rec


def describe(rec: IntakeRecord) -> dict:
    data = json.loads(rec.detail)
    needs_confirmation = bool(data.get("requires_identity") or is_relay(data.get("email", "")))
    if rec.state == "review" and "requires_identity" not in data:
        # Legacy pending records did not retain a reliable identity flag.
        needs_confirmation = True
    return {
        "id": rec.id, "channel": rec.channel, "method": rec.method, "state": rec.state,
        "inquiry_id": rec.inquiry_id, "reason": rec.reason,
        "arrived_at": rec.arrived_at.isoformat() + "Z",
        **{key: data.get(key, "") for key in ("email", "company", "name", "country",
            "message", "subject", "phone", "models", "quantity", "categories")},
        "requires_identity": needs_confirmation,
    }
