"""Actor-scoped read models for the sales desk. Never query customer data from other apps."""
from .time_utils import utc_now
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from .auth.dependencies import (
    has_permission, require_permission, PERMISSION_DASHBOARD_OWN,
    PERMISSION_DASHBOARD_TEAM, PERMISSION_REPLIES_APPROVE,
)
from .database import get_db
from .intake_store import IntakeRecord
from .models import Customer, FollowUpTask, Inquiry, Product, ReplyHistory, SalesPipeline, User
from .ai.budget import public_mode

router = APIRouter(prefix="/api/workspace", tags=["workspace"])
actor = require_permission(PERMISSION_DASHBOARD_OWN)


def _scope(user):
    if has_permission(user, PERMISSION_DASHBOARD_TEAM):
        return True, True, True
    mine = Inquiry.owner_id == user.id
    return mine, Customer.inquiries.any(mine), FollowUpTask.owner_id == user.id


def _person(item):
    return item.customer.company_name if item.customer else "未关联客户"


@router.get("/mode")
def mode(user: User = Depends(actor)):
    return public_mode(user.role == "ADMIN")


@router.get("/today")
def today(user: User = Depends(actor), db: Session = Depends(get_db)):
    mine, customer_filter, task_filter = _scope(user)
    now = utc_now()
    stages = dict(db.execute(select(Inquiry.status, func.count(Inquiry.id))
                             .where(mine).group_by(Inquiry.status)).all())
    unresolved = [mine, Inquiry.status.notin_(("CLOSED", "REPLIED", "FOLLOW_UP")),
                  Inquiry.first_response_at.is_(None)]
    pending = [task_filter, FollowUpTask.status.in_(("PENDING", "OVERDUE"))]
    due = lambda i: i.sla_deadline or i.created_at + timedelta(hours=24)
    cases = db.scalars(select(Inquiry).options(joinedload(Inquiry.customer),
                       joinedload(Inquiry.owner)).where(*unresolved)
                       .order_by(Inquiry.sla_deadline.asc(), Inquiry.id.desc()).limit(12)).all()
    tasks = db.scalars(select(FollowUpTask).where(*pending)
                       .order_by(FollowUpTask.due_date, FollowUpTask.id).limit(12)).all()
    reviews = None
    if has_permission(user, PERMISSION_REPLIES_APPROVE):
        reviews = db.scalar(select(func.count(ReplyHistory.id)).join(
            Inquiry, ReplyHistory.inquiry_id == Inquiry.id).where(
            mine, ReplyHistory.status.in_(("DRAFT", "REVIEWING"))))
    return {
        "scope": "team" if has_permission(user, PERMISSION_DASHBOARD_TEAM) else "mine",
        "stages": stages, "inquiries": sum(stages.values()),
        "products": db.scalar(select(func.count(Product.id))),
        "customers": db.scalar(select(func.count(Customer.id)).where(customer_filter)),
        "unanswered": db.scalar(select(func.count(Inquiry.id)).where(*unresolved)),
        "followups": db.scalar(select(func.count(FollowUpTask.id)).where(*pending)),
        "overdue_tasks": db.scalar(select(func.count(FollowUpTask.id)).where(
            *pending, FollowUpTask.due_date < now)),
        "won": db.scalar(select(func.count(SalesPipeline.id)).join(
            Inquiry, SalesPipeline.inquiry_id == Inquiry.id).where(mine, SalesPipeline.stage == "WON")),
        "reviews": reviews,
        "pending_channels": (db.scalar(select(func.count(IntakeRecord.id)).where(
            IntakeRecord.state == "review")) if user.role in ("ADMIN","SALES_MANAGER") else 0),
        "queue": [{"id": i.id, "customer": _person(i), "country": i.customer.country if i.customer else "",
                   "subject": i.content[:160], "owner": i.owner.display_name if i.owner else None,
                   "status": i.status, "due": due(i).isoformat()+"Z"} for i in cases],
        "tasks": [{"id": t.id, "inquiry_id": t.inquiry_id, "title": t.title,
                   "priority": t.priority, "due": t.due_date.isoformat()+"Z"} for t in tasks],
        "mode": public_mode(user.role == "ADMIN"),
    }


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=80),
           user: User = Depends(actor), db: Session = Depends(get_db)):
    query = q.strip()
    if not query:
        return []
    mine, customers, _ = _scope(user)

    def contains(*fields):
        return or_(*(field.icontains(query, autoescape=True) for field in fields))

    contact = contains(Customer.company_name, Customer.contact_name, Customer.email, Customer.country)
    cases = db.scalars(select(Inquiry).options(joinedload(Inquiry.customer)).where(
        mine, or_(contains(Inquiry.content), Inquiry.customer.has(contact)))
        .order_by(Inquiry.created_at.desc()).limit(5))
    result = [{"kind":"inquiry","id":i.id,"title":_person(i),"detail":i.content[:95]} for i in cases]
    people = db.scalars(select(Customer).where(customers, contact).order_by(Customer.company_name).limit(4))
    result.extend({"kind":"customer","id":c.id,"title":c.company_name,"detail":c.contact_name} for c in people)
    catalog = db.scalars(select(Product).where(contains(Product.product_name, Product.model_number,
                          Product.category, Product.sku)).order_by(Product.model_number).limit(6))
    result.extend({"kind":"product","id":p.id,"title":p.model_number or p.sku,
                   "detail":p.product_name or p.name} for p in catalog)
    return result
