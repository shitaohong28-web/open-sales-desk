from contextlib import asynccontextmanager
import json

import os
import re
from .time_utils import utc_now
from datetime import datetime, timedelta, timezone

from pathlib import Path
from typing import Optional
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .directory_import import router as directory_router
from .intake import router as intake_router, workers
from .inquiry_progress import advance_preparation
from .inquiry_context import inquiry_input, product_tokens, mentioned
from .intake_store import lock_writer, last_contact_dates
from . import profile as workspace_profile
from .workspace import router as desk_router
from .workspace_knowledge import router as knowledge_router
from .workspace_marketing import router as marketing_router
from .ai import InquiryAnalyzer
from .knowledge import shared as shared_knowledge
from .ai.client import AIServiceError
from .ai.reply_generator import ReplyGenerator
from .ai.reply_validator import validate_reply
from .ai.usage import tracked_ai_call
from .audit import (
    model_snapshot,
    parse_audit_json,
    record_audit,
    reset_audit_ip,
    set_audit_ip,
)
from .auth import (
    JWTConfigurationError,
    create_access_token,
    get_access_token_expire_minutes,
    get_current_user,
    hash_password,
    require_permission,
    require_role,
    verify_and_update_password,
)
from .auth.dependencies import (
    PERMISSION_AUDIT_READ,
    PERMISSION_CUSTOMERS_READ_OWN,
    PERMISSION_DASHBOARD_OWN,
    PERMISSION_FOLLOW_UPS_MANAGE_OWN,
    PERMISSION_INQUIRIES_ASSIGN,
    PERMISSION_INQUIRIES_CREATE,
    PERMISSION_INQUIRIES_READ_OWN,
    PERMISSION_INQUIRIES_UPDATE_OWN,
    PERMISSION_KNOWLEDGE_MANAGE,
    PERMISSION_KNOWLEDGE_SEARCH,
    PERMISSION_PRODUCTS_MANAGE,
    PERMISSION_PRODUCTS_MATCH,
    PERMISSION_PRODUCTS_READ,
    PERMISSION_REPLIES_APPROVE,
    PERMISSION_REPLIES_DRAFT_OWN,
    PERMISSION_USERS_MANAGE,
    PERMISSION_USERS_READ,
    ROLE_PERMISSIONS,
)


from .database import PROJECT_ROOT, get_db
from .knowledge import (
    EmbeddingService,
    KnowledgeParseError,
    classify_chunk,
    chunk_text,
    parse_document,
    search_documents,
)
from .models import (
    AIModelConfig,
    AIUsageLog,
    AuditLog,
    Customer,
    FileAsset,
    FollowUpTask,
    Inquiry,
    KnowledgeDocument,
    KnowledgeEmbedding,
    KnowledgeChunk,
    Product,
    ProductSalesMetric,
    ProductKnowledgeProfile,
    ProductFAQ,
    ProductKnowledgeAudit,
    ProductMarketingContent,
    ReplyHistory,
    SalesPipeline,
    PipelineStageHistory,
    User,
)
from .security.file_security import (
    MAX_FILE_SIZE,
    FileSecurityError,
    FileSecurityResult,
    inspect_file,
)
from .schemas import (
    AIModelConfigOut,
    AIUsageMetric,
    AIUsageSummary,
    AnalysisOut,
    AuditLogOut,
    AuthStatusOut,
    BootstrapAdminRequest,
    CustomerUpdate,
    CustomerOut,
    DashboardStats,
    FollowUpCreate,
    FollowUpOut,
    FollowUpUpdate,
    InquiryAIAnalysisOut,
    InquiryAnalysisRequest,
    InquiryCreate,
    InquiryCustomerOut,
    InquiryDetailOut,
    InquiryListOut,
    InquiryOwnerUpdate,
    InquiryStatusUpdate,
    KnowledgeDocumentOut,
    KnowledgeChunkOut,
    KnowledgeChunkUpdate,
    KnowledgeDocumentUpdate,
    KnowledgeSearchRequest,
    KnowledgeSearchResult,
    ProductCreate,
    ProductMatchOut,
    ProductMatchRequest,
    ProductSalesMetricOut,
    CountryProductsOut,
    ProductRecommendationRequest,
    ProductRecommendationOut,
    ProductKnowledgeProfileUpdate,
    ProductKnowledgeProfileOut,
    ProductCompletenessOut,
    ProductFAQCreate,
    ProductFAQUpdate,
    ProductFAQOut,
    ProductMarketingGenerateRequest,
    ProductMarketingUpdate,
    ProductMarketingContentOut,
    ProductOut,
    ProductUpdate,
    ReplyGenerateOut,
    ReplyGenerateRequest,
    ReplyHistoryCreate,
    ReplyHistoryOut,
    PendingReplyOut,
    ReplyReviewRequest,
    ReplyReviewOut,
    ReplyValidationOut,
    ReplyValidationRequest,
    SalesPipelineCreate,
    SalesPipelineOut,
    SalesPipelineUpdate,
    PipelineStageHistoryOut,
    MyWorkOut,
    MyWorkSummary,
    MeOut,
    TokenOut,
    UserCreate,
    UserOut,
    UserSummaryOut,
    UserUpdate,
)
from .sales_events import log_pipeline_change

from .product_intelligence import (
    calculate_product_metrics,
    country_product_metrics,
    recommend_products,
    save_product_metrics_snapshot,
)
from .product_knowledge import (
    calculate_product_completeness,
    generate_product_faqs,
    generate_product_profile,
    product_knowledge_context,
    profile_values,
    refresh_profile_stats,
)
from .product_marketing import (
    append_content_version,
    content_values as marketing_content_values,
    generate_marketing_content,
)
from .seed import init_database
from .seed import database_health
from .logging import RequestLoggingMiddleware, configure_logging
from .tasks import enqueue_task, execute_task

configure_logging()
@asynccontextmanager
async def lifespan(application: FastAPI):
    init_database()
    async with workers():
        yield


app = FastAPI(title="Open Sales Desk API", version="1.0.2", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(RequestLoggingMiddleware)
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def storage_root() -> Path:
    return Path(os.getenv("STORAGE_ROOT", str(PROJECT_ROOT / "uploads"))).resolve()


def stored_file_path(path: Path) -> str:
    try:
        return path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(path)


@app.middleware("http")
async def bind_audit_request_ip(request: Request, call_next):
    token = set_audit_ip(request.client.host if request.client else "")
    try:
        return await call_next(request)
    finally:
        reset_audit_ip(token)

PRODUCT_SEARCH_FIELDS = (
    Product.product_name,
    Product.model_number,
    Product.category,
    Product.material,
    Product.description,
    Product.keywords,
)

INQUIRY_STATUSES = {
    "NEW",
    "ANALYZED",
    "PRODUCT_MATCHED",
    "REPLY_DRAFTED",
    "REPLIED",
    "FOLLOW_UP",
    "CLOSED",
}
REPLY_REVIEW_STATUSES = {"DRAFT", "REVIEWING", "APPROVED", "FAILED"}
USER_ROLES = {"ADMIN", "SALES_MANAGER", "SALES"}
USER_STATUSES = {"ACTIVE", "DISABLED"}
SLA_HOURS = 24


def parse_json_object(value: Optional[str]) -> dict:
    try:
        parsed = json.loads(value or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def parse_json_list(value: Optional[str]) -> list[dict]:
    try:
        parsed = json.loads(value or "[]")
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def parse_string_list(value: Optional[str]) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if str(item).strip()]


def user_summary(user: Optional[User]) -> Optional[UserSummaryOut]:
    if user is None:
        return None
    return UserSummaryOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        role=user.role,
        status=user.status,
    )


def require_team_manager(actor: User) -> None:
    if actor.role not in {"ADMIN", "SALES_MANAGER"}:
        raise HTTPException(
            status_code=403,
            detail="ADMIN or SALES_MANAGER role is required.",
        )


def require_owned_resource(
    actor: User,
    owner_id: Optional[int],
) -> None:
    """Restrict SALES users to records explicitly assigned to them."""

    if actor.role in {"ADMIN", "SALES_MANAGER"}:
        return
    if owner_id != actor.id:
        raise HTTPException(
            status_code=403,
            detail="SALES users can only access their own work.",
        )


def require_customer_scope(db: Session, actor: User, customer_id: int) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    if actor.role == "SALES" and not db.scalar(
        select(Inquiry.id).where(
            Inquiry.customer_id == customer_id, Inquiry.owner_id == actor.id
        ).limit(1)
    ):
        raise HTTPException(status_code=403, detail="SALES users can only access their own customers.")
    return customer


def scoped_owner_id(
    requested_owner_id: Optional[int],
    actor: User,
) -> Optional[int]:
    if actor.role in {"ADMIN", "SALES_MANAGER"}:
        return requested_owner_id
    if requested_owner_id is not None and requested_owner_id != actor.id:
        raise HTTPException(
            status_code=403,
            detail="SALES users can only access their own work.",
        )
    return actor.id


def ensure_inquiry_sla(
    inquiry: Inquiry,
    now: Optional[datetime] = None,
) -> None:
    if inquiry.sla_deadline is None:
        base_time = inquiry.created_at or now or utc_now()
        inquiry.sla_deadline = base_time + timedelta(hours=SLA_HOURS)


def inquiry_sla_status(
    inquiry: Inquiry,
    now: Optional[datetime] = None,
) -> str:
    ensure_inquiry_sla(inquiry, now)
    current_time = now or utc_now()
    if inquiry.first_response_at is not None:
        return (
            "MET"
            if inquiry.first_response_at <= inquiry.sla_deadline
            else "OVERDUE"
        )
    # Legacy replied/closed records may predate first_response_at. They are
    # considered resolved instead of being reported as false SLA breaches.
    if inquiry.status in {"REPLIED", "CLOSED"}:
        return "MET"
    return "OVERDUE" if current_time > inquiry.sla_deadline else "PENDING"


def unresolved_sla_conditions(now: Optional[datetime] = None) -> tuple:
    current_time = now or utc_now()
    return (
        Inquiry.first_response_at.is_(None),
        Inquiry.sla_deadline.is_not(None),
        Inquiry.sla_deadline < current_time,
        Inquiry.status.not_in(["REPLIED", "CLOSED"]),
    )


def get_assignable_user(db: Session, owner_id: int) -> User:
    owner = db.get(User, owner_id)
    if owner is None:
        raise HTTPException(status_code=404, detail="Sales user not found.")
    if owner.status != "ACTIVE":
        raise HTTPException(
            status_code=409,
            detail="Disabled users cannot receive new assignments.",
        )
    return owner


def user_out(db: Session, user: User) -> UserOut:
    assigned_inquiries = db.scalar(
        select(func.count(Inquiry.id)).where(Inquiry.owner_id == user.id)
    ) or 0
    assigned_tasks = db.scalar(
        select(func.count(FollowUpTask.id)).where(
            FollowUpTask.owner_id == user.id,
            FollowUpTask.status.in_(["PENDING", "OVERDUE"]),
        )
    ) or 0
    sla_overdue = db.scalar(
        select(func.count(Inquiry.id)).where(
            Inquiry.owner_id == user.id,
            *unresolved_sla_conditions(),
        )
    ) or 0
    return UserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        role=user.role,
        status=user.status,
        created_at=user.created_at,
        updated_at=user.updated_at,
        last_login_at=user.last_login_at,
        assigned_inquiries=assigned_inquiries,
        assigned_tasks=assigned_tasks,
        sla_overdue=sla_overdue,
    )


def parse_knowledge_sources(value: Optional[str]) -> list[dict]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    sources = []
    for item in parsed:
        if isinstance(item, dict):
            sources.append({
                "document_name": str(
                    item.get("document_name") or item.get("name") or ""
                ),
                "chunk_id": int(item.get("chunk_id") or 0),
                "content": str(item.get("content") or item.get("excerpt") or ""),
                "category": str(item.get("category") or "faq"),
                "importance": str(item.get("importance") or "LOW"),
                **({"provenance": item["provenance"]} if item.get("provenance") else {}),
            })
        elif isinstance(item, str):
            sources.append({
                "document_name": item,
                "chunk_id": 0,
                "content": "",
                "category": "faq",
                "importance": "LOW",
            })
    return sources


def parse_product_knowledge_sources(value: Optional[str]) -> list[dict]:
    try:
        parsed = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [{
        "product_id": int(item.get("product_id") or 0),
        "knowledge_field": str(item.get("knowledge_field") or ""),
        "source": str(item.get("source") or ""),
        "summary": str(item.get("summary") or ""),
    } for item in parsed if isinstance(item, dict) and item.get("product_id")]


def inquiry_customer(inquiry: Inquiry) -> InquiryCustomerOut:
    if not inquiry.customer:
        return InquiryCustomerOut()
    return InquiryCustomerOut(
        id=inquiry.customer.id,
        company_name=inquiry.customer.company_name,
        contact_name=inquiry.customer.contact_name,
        email=inquiry.customer.email,
        country=inquiry.customer.country,
    )


def product_requirement(inquiry: Inquiry) -> str:
    analysis = parse_json_object(inquiry.analysis_result)
    return str(
        analysis.get("product")
        or analysis.get("customer_intent")
        or inquiry.content[:100]
    )


def reply_out(reply: ReplyHistory) -> ReplyHistoryOut:
    return ReplyHistoryOut(
        id=reply.id,
        inquiry_id=reply.inquiry_id,
        subject=reply.subject,
        body=reply.body,
        reply_type=reply.reply_type,
        version=reply.version,
        created_at=reply.created_at,
        created_by=reply.created_by,
        knowledge_sources=parse_knowledge_sources(reply.knowledge_sources),
        product_knowledge_sources=parse_product_knowledge_sources(reply.product_knowledge_sources),
        status=reply.status,
        reviewed_at=reply.reviewed_at,
        reviewed_by=reply.reviewed_by,
        review_note=reply.review_note,
        risk_level=reply.risk_level,
        risk_warnings=parse_string_list(reply.risk_warnings),
    )


def pending_reply_out(db: Session, reply: ReplyHistory) -> PendingReplyOut:
    return PendingReplyOut(
        id=reply.id,
        inquiry_id=reply.inquiry_id,
        subject=reply.subject,
        body=reply.body,
        reply_type=reply.reply_type,
        version=reply.version,
        status=reply.status,
        created_at=reply.created_at,
        created_by=reply.created_by,
        risk_level=reply.risk_level,
        risk_warnings=parse_string_list(reply.risk_warnings),
        warnings=parse_string_list(reply.risk_warnings),
        knowledge_sources=parse_knowledge_sources(reply.knowledge_sources),
        product_knowledge_sources=parse_product_knowledge_sources(reply.product_knowledge_sources),
        reviewed_at=reply.reviewed_at,
        reviewed_by=reply.reviewed_by,
        review_note=reply.review_note,
        conversation_id=None,
        customer=inquiry_customer(reply.inquiry),
        inquiry_content=reply.inquiry.content,
    )


def refresh_overdue_tasks(db: Session) -> None:
    now = utc_now()
    tasks = db.scalars(
        select(FollowUpTask).where(
            FollowUpTask.status == "PENDING",
            FollowUpTask.due_date < now,
        )
    ).all()
    if tasks:
        for task in tasks:
            task.status = "OVERDUE"
        db.commit()


def follow_up_priority(inquiry: Inquiry) -> str:
    content = inquiry.content.lower()
    high_keywords = ("urgent", "asap", "large quantity", "bulk order", "immediately")
    if any(keyword in content for keyword in high_keywords):
        return "HIGH"

    analysis = parse_json_object(inquiry.analysis_result)
    has_product = bool(str(analysis.get("product") or "").strip()) or bool(
        parse_json_list(inquiry.matched_products)
    )
    has_quantity = bool(str(analysis.get("quantity") or "").strip()) or bool(
        re.search(r"\b\d[\d,.\s]*\s*(pcs?|pieces?|sets?|units?|containers?)\b", content)
    )
    return "LOW" if not has_product and not has_quantity else "MEDIUM"


def ensure_default_follow_up_task(db: Session, inquiry: Inquiry) -> None:
    existing = db.scalar(
        select(FollowUpTask.id).where(
            FollowUpTask.inquiry_id == inquiry.id,
            FollowUpTask.status.in_(["PENDING", "OVERDUE"]),
        ).limit(1)
    )
    if existing:
        return
    task = FollowUpTask(
        inquiry_id=inquiry.id,
        owner_id=inquiry.owner_id,
        title="Follow up customer reply",
        description="Review the reply draft and follow up with the customer.",
        priority=follow_up_priority(inquiry),
        status="PENDING",
        due_date=utc_now() + timedelta(days=3),
    )
    db.add(task)
    db.flush()
    enqueue_task(
        db,
        "FOLLOW_UP_CHECK",
        {"inquiry_id": inquiry.id},
        scheduled_at=task.due_date,
    )


def follow_up_out(task: FollowUpTask) -> FollowUpOut:
    return FollowUpOut(
        id=task.id,
        inquiry_id=task.inquiry_id,
        owner_id=task.owner_id,
        owner=user_summary(task.owner),
        customer=inquiry_customer(task.inquiry),
        inquiry_content=task.inquiry.content,
        title=task.title,
        description=task.description,
        priority=task.priority,
        status=task.status,
        due_date=task.due_date,
        created_at=task.created_at,
        completed_at=task.completed_at,
    )


def naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def register_file_asset(
    db: Session,
    inspected: FileSecurityResult,
    source: str,
    user: User,
) -> FileAsset:
    duplicate = db.scalar(
        select(FileAsset.id)
        .where(
            FileAsset.file_hash == inspected.file_hash,
            FileAsset.status.in_(["SCANNED", "PROCESSED"]),
        )
        .limit(1)
    )
    asset = FileAsset(
        filename=inspected.filename,
        file_hash=inspected.file_hash,
        file_type=inspected.file_type,
        size=inspected.size,
        source=source,
        uploaded_by=user.id,
        status="BLOCKED" if duplicate else "SCANNED",
    )
    db.add(asset)
    db.flush()
    if duplicate:
        db.commit()
        raise HTTPException(status_code=409, detail="Duplicate file content is not allowed.")
    return asset


def secure_upload(
    db: Session,
    filename: str,
    content: bytes,
    content_type: Optional[str],
    source: str,
    user: User,
    *,
    allowed_extensions: Optional[frozenset[str]] = None,
) -> tuple[FileSecurityResult, FileAsset]:
    try:
        inspected = inspect_file(
            filename,
            content,
            content_type,
            allowed_extensions=(
                allowed_extensions
                if allowed_extensions is not None
                else frozenset({".pdf", ".docx", ".xlsx", ".txt"})
            ),
        )
    except FileSecurityError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return inspected, register_file_asset(db, inspected, source, user)


def knowledge_document_out(
    db: Session,
    document: KnowledgeDocument,
) -> KnowledgeDocumentOut:
    preview = " ".join((document.content or "").split())
    chunks = db.scalars(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document.id)
        .order_by(KnowledgeChunk.chunk_index)
    ).all()
    embedding_records = db.scalars(
        select(KnowledgeEmbedding)
        .join(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document.id)
    ).all()
    ready_count = sum(record.status == "READY" for record in embedding_records)
    if chunks and ready_count == len(chunks):
        embedding_status = "READY"
    elif embedding_records:
        embedding_status = "FAILED"
    else:
        embedding_status = "MISSING"
    embedding_model = next(
        (record.model for record in embedding_records if record.status == "READY"),
        embedding_records[0].model if embedding_records else "",
    )
    importance = "LOW"
    if any(chunk.importance == "HIGH" for chunk in chunks):
        importance = "HIGH"
    elif any(chunk.importance == "MEDIUM" for chunk in chunks):
        importance = "MEDIUM"
    return KnowledgeDocumentOut(
        id=document.id,
        name=document.name,
        file_type=document.file_type,
        file_path=Path(document.file_path).name,
        processing_status=document.processing_status,
        is_active=document.is_active,
        content_preview=preview[:240],
        chunks_count=len(chunks),
        categories=sorted({chunk.category for chunk in chunks}),
        importance=importance,
        embedding_status=embedding_status,
        embedding_model=embedding_model,
        uploaded_by=(
            user_summary(db.get(User, document.uploaded_by))
            if document.uploaded_by else None
        ),
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def active_knowledge_documents(db: Session) -> list[KnowledgeDocument]:
    return list(db.scalars(
        select(KnowledgeDocument).where(
            KnowledgeDocument.processing_status == "PROCESSED",
            KnowledgeDocument.is_active.is_(True),
            KnowledgeDocument.is_deleted.is_(False),
        )
    ).all())


def governed_chunks(db: Session) -> list[KnowledgeChunk]:
    document_ids = [document.id for document in active_knowledge_documents(db)]
    if not document_ids:
        return []
    return list(db.scalars(
        select(KnowledgeChunk).where(
            KnowledgeChunk.document_id.in_(document_ids),
            KnowledgeChunk.is_active.is_(True),
        )
    ).all())


def analyze_with_usage(
    db: Session,
    inquiry_text: str,
    user_id: Optional[int] = None,
) -> dict[str, str]:
    return tracked_ai_call(
        db,
        user_id=user_id,
        task_type="inquiry_analysis",
        request_value=inquiry_text,
        operation=lambda: InquiryAnalyzer().analyze(inquiry_text),
    )


def retrieve_knowledge(
    db: Session,
    query: str,
    limit: int,
    category: Optional[str] = None,
    mode: str = "hybrid",
    user_id: Optional[int] = None,
) -> list[dict]:
    def operation() -> list[dict]:
        if shared_knowledge.enabled():
            return shared_knowledge.retrieve(query,limit=limit,category=category)
        chunks = governed_chunks(db)
        if not chunks:
            return []
        chunk_ids = [chunk.id for chunk in chunks]
        embeddings = []
        query_embedding = []
        if mode in {"vector", "hybrid"}:
            embeddings = db.scalars(
                select(KnowledgeEmbedding).where(
                    KnowledgeEmbedding.status == "READY",
                    KnowledgeEmbedding.chunk_id.in_(chunk_ids),
                )
            ).all()
            service = EmbeddingService()
            try:
                query_embedding.extend(tracked_ai_call(
                    db,
                    user_id=user_id,
                    task_type="embedding",
                    request_value=query,
                    model=service.model,
                    operation=lambda: service.embed_query(query),
                ))
            except (AIServiceError, ValueError) as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
        return search_documents(
            chunks, query, limit, category, mode, embeddings, query_embedding,
            0.4, 0.5, 0.1, 0,
        )

    return tracked_ai_call(
        db,
        user_id=user_id,
        task_type="knowledge_search",
        request_value={"query": query, "limit": limit, "category": category, "mode": mode},
        operation=operation,
    )


def inquiry_list_out(inquiry: Inquiry) -> InquiryListOut:
    ensure_inquiry_sla(inquiry)
    return InquiryListOut(
        id=inquiry.id,
        customer=inquiry_customer(inquiry),
        content=inquiry.content,
        product_requirement=product_requirement(inquiry),
        status=inquiry.status,
        source=inquiry.source,
        owner_id=inquiry.owner_id,
        owner=user_summary(inquiry.owner),
        first_response_at=inquiry.first_response_at,
        sla_deadline=inquiry.sla_deadline,
        sla_status=inquiry_sla_status(inquiry),
        created_at=inquiry.created_at,
    )


def get_inquiry_or_404(db: Session, inquiry_id: int) -> Inquiry:
    inquiry = db.get(Inquiry, inquiry_id)
    if not inquiry:
        raise HTTPException(status_code=404, detail="Inquiry not found.")
    return inquiry


def find_product_matches(
    db: Session,
    requirement_text: str,
    limit: int = 5,
) -> list[ProductMatchOut]:
    requirement = requirement_text.casefold()
    labels = {"model":"型号","name":"产品名","category":"分类","material":"材质",
              "keywords":"关键词","description":"描述"}
    tokens = product_tokens(requirement)
    matches = []
    for product in db.scalars(select(Product)).all():
        weighted_fields = [
            ("model", product.model_number, 45),
            ("name", product.product_name, 30),
            ("category", product.category, 18),
            ("material", product.material, 18),
            ("keywords", product.keywords, 12),
            ("description", product.description, 8),
        ]
        score = 0
        exact_model = False
        reasons = []
        for label, value, weight in weighted_fields:
            normalized = (value or "").lower().strip()
            if not normalized:
                continue
            if label == "model":
                # Adjacent punctuation and Chinese are valid separators. Prefixes of a
                # different model (e.g. AA-4 vs AA-42) must not look like an exact match.
                code = re.escape(normalized)
                if re.search(r"(?<![a-z0-9_/-])" + code + r"(?![a-z0-9_/-]|\.[a-z0-9])", requirement):
                    exact_model = True
                    reasons.append(f"型号完全匹配 · {value}")
                continue
            if mentioned(normalized, requirement):
                score += weight
                reasons.append(f"{labels[label]} · {value}")
                continue
            field_tokens = product_tokens(normalized)
            overlap = tokens & field_tokens
            if overlap:
                score += min(weight, max(4, len(overlap) * 6))
                reasons.append(f"{labels[label]} · {', '.join(sorted(overlap))}")
        if score or exact_model:
            matches.append(ProductMatchOut(
                product_id=product.id,
                model_number=product.model_number,
                product_name=product.product_name,
                match_reason=reasons[0] if exact_model else "　".join(reasons[:3]),
                match_score=100 if exact_model else min(99, score),
            ))
    # Do not present unrelated keyword candidates alongside an explicitly requested SKU.
    exact = [item for item in matches if item.match_score == 100]
    if exact:
        return sorted(exact, key=lambda item: requirement.find(item.model_number.casefold()))[:limit]
    return sorted(matches, key=lambda item: item.match_score, reverse=True)[:limit]


def hydrate_product_matches(
    db: Session,
    submitted_products: list,
) -> list[dict]:
    matched_products = []
    for submitted in submitted_products:
        values = (
            submitted.model_dump()
            if hasattr(submitted, "model_dump")
            else dict(submitted)
        )
        product_id = values.get("product_id")
        model_number = str(values.get("model_number") or "")
        product = db.get(Product, product_id) if product_id else None
        if product is None and model_number:
            product = db.scalar(
                select(Product).where(Product.model_number == model_number)
            )
        if product is not None:
            values.update({
                "product_id": product.id,
                "product_name": product.product_name,
                "model_number": product.model_number,
                "category": product.category,
                "material": product.material,
                "description": product.description,
                "moq": product.moq,
                "oem_odm": product.oem_odm,
            })
        matched_products.append(values)
    return matched_products


def generate_sales_reply(
    db: Session,
    inquiry_text: str,
    matched_products: list[dict],
    reply_type: str = "initial",
    language: str = "English",
    tone: str = "professional",
    user_id: Optional[int] = None,
) -> dict:
    enriched_products, product_sources = product_knowledge_context(db, matched_products)
    knowledge_query = " ".join(
        [inquiry_text]
        + [
            f"{item.get('product_name', '')} {item.get('model_number', '')}"
            for item in enriched_products
        ]
    )
    knowledge_context = retrieve_knowledge(
        db,
        knowledge_query,
        limit=3,
        mode="hybrid",
        user_id=user_id,
    )
    result = tracked_ai_call(
        db,
        user_id=user_id,
        task_type="reply_generation",
        request_value={
            "inquiry": inquiry_text,
            "products": enriched_products,
            "knowledge": knowledge_context,
            "reply_type": reply_type,
        },
        operation=lambda: ReplyGenerator().generate(
            inquiry_text=inquiry_text,
            matched_products=enriched_products,
            reply_type=reply_type,
            language=language,
            tone=tone,
            knowledge_context=knowledge_context,
        ),
    )
    result["product_knowledge_sources"] = product_sources
    return result


def save_reply_history(
    db: Session,
    inquiry: Inquiry,
    subject: str,
    body: str,
    reply_type: str,
    created_by: str,
    knowledge_sources: Optional[list[dict]] = None,
    product_knowledge_sources: Optional[list[dict]] = None,
    commit: bool = True,
) -> ReplyHistory:
    latest_version = db.scalar(
        select(func.max(ReplyHistory.version)).where(
            ReplyHistory.inquiry_id == inquiry.id
        )
    ) or 0
    sources = shared_knowledge.validate_sources(db, knowledge_sources or [])
    validation = validate_reply(subject, body, sources)
    reply = ReplyHistory(
        inquiry_id=inquiry.id,
        subject=subject,
        body=body,
        reply_type=reply_type,
        version=latest_version + 1,
        created_by=created_by,
        knowledge_sources=json.dumps(sources, ensure_ascii=False),
        product_knowledge_sources=json.dumps(product_knowledge_sources or [], ensure_ascii=False),
        status="DRAFT",
        risk_level=validation["risk_level"],
        risk_warnings=json.dumps(validation["warnings"], ensure_ascii=False),
    )
    db.add(reply)
    db.flush()
    advance_preparation(db, inquiry, "REPLY_DRAFTED")
    if inquiry.status == "REPLY_DRAFTED":
        ensure_default_follow_up_task(db, inquiry)
    if commit:
        db.commit()
        db.refresh(reply)
    else:
        db.flush()
    return reply


def product_from_payload(payload: ProductCreate, product: Optional[Product] = None) -> Product:
    item = product or Product()
    values = payload.model_dump()
    for field, value in values.items():
        setattr(item, field, value.strip() if isinstance(value, str) else value)
    # Keep the stage-one columns populated for old queries and existing databases.
    item.sku = item.model_number
    item.name = item.product_name
    return item


@app.get("/api/health")
def health() -> dict[str, object]:
    from .ai.budget import public_mode
    storage = storage_root()
    storage_status = (
        "ready"
        if storage.is_dir() and os.access(storage, os.W_OK)
        else "unavailable"
    )
    return {
        "status": "ok",
        "message": "Open Sales Desk backend is ready",
        **database_health(),
        "ai_mode": public_mode()["ai"],
        "embedding_mode": "local",
        "storage_status": storage_status,
        "worker_status": "manual_ready",
    }


def auth_token_out(db: Session, user: User) -> TokenOut:
    try:
        token = create_access_token(user.id, user.token_version)
        expires_in = get_access_token_expire_minutes() * 60
    except JWTConfigurationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return TokenOut(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=user_out(db, user),
    )


@app.get("/api/auth/status", response_model=AuthStatusOut)
def auth_status(db: Session = Depends(get_db)) -> AuthStatusOut:
    initialized = bool(db.scalar(
        select(User.id).where(User.password_hash != "").limit(1)
    ))
    return AuthStatusOut(
        initialized=initialized,
        bootstrap_required=not initialized,
        workspace_name=workspace_profile.display_name(db),
        workspace_locked=bool(workspace_profile.locked_name()),
        setup_protected=not initialized and workspace_profile.owner_required(),
        authenticated=False,
        user=None,
    )


@app.post("/api/auth/bootstrap", response_model=TokenOut, status_code=201)
def bootstrap_admin(
    payload: BootstrapAdminRequest,
    db: Session = Depends(get_db),
) -> TokenOut:
    lock_writer(db)
    if db.scalar(select(User.id).where(User.password_hash != "").limit(1)):
        raise HTTPException(
            status_code=409,
            detail="Authentication is already initialized.",
        )
    workspace_profile.verify_owner(payload.setup_code)
    if not workspace_profile.locked_name() and payload.workspace_name:
        workspace_profile.update_name(db, payload.workspace_name)
    username = payload.username.strip().lower()
    email = payload.email.strip().lower()
    if db.scalar(select(User.id).limit(1)):
        raise HTTPException(409, "此工作区已有账号。")
    user = User(
        username=username, display_name=payload.display_name.strip() or "Administrator", email=email,
        role="ADMIN", status="ACTIVE", password_hash=hash_password(payload.password), token_version=0,
    )
    db.add(user)
    try:
        db.flush()
        record_audit(
            db,
            user,
            "AUTH_BOOTSTRAP",
            "USER",
            user.id,
            after_data=model_snapshot(
                user,
                ("username", "display_name", "email", "role", "status"),
            ),
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Authentication was initialized by another request.",
        ) from exc
    workspace_profile.finish_setup()
    db.refresh(user)
    return auth_token_out(db, user)


@app.post("/api/auth/login", response_model=TokenOut)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> TokenOut:
    identity = form.username.strip().lower()
    user = db.scalar(
        select(User)
        .where(
            or_(
                func.lower(User.username) == identity,
                func.lower(User.email) == identity,
            )
        )
        .limit(1)
    )
    stored_hash = user.password_hash if user is not None else ""
    valid, replacement_hash = verify_and_update_password(
        form.password,
        stored_hash,
    )
    if user is None or not valid:
        record_audit(
            db,
            user,
            "AUTH_LOGIN_FAILED",
            "USER",
            user.id if user else identity,
            after_data={"identity": identity, "reason": "INVALID_CREDENTIALS"},
        )
        db.commit()
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.status != "ACTIVE":
        record_audit(
            db,
            user,
            "AUTH_LOGIN_FAILED",
            "USER",
            user.id,
            after_data={"identity": identity, "reason": "USER_DISABLED"},
        )
        db.commit()
        raise HTTPException(status_code=403, detail="User account is disabled.")
    if replacement_hash:
        user.password_hash = replacement_hash
    user.last_login_at = utc_now()
    user.updated_at = utc_now()
    record_audit(
        db,
        user,
        "AUTH_LOGIN",
        "USER",
        user.id,
        after_data={"last_login_at": user.last_login_at},
    )
    db.commit()
    db.refresh(user)
    return auth_token_out(db, user)


@app.post("/api/auth/logout", status_code=204)
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    previous_version = current_user.token_version
    current_user.token_version += 1
    current_user.updated_at = utc_now()
    record_audit(
        db,
        current_user,
        "AUTH_LOGOUT",
        "USER",
        current_user.id,
        before_data={"token_version": previous_version},
        after_data={"token_version": current_user.token_version},
    )
    db.commit()


@app.get("/api/auth/me", response_model=MeOut)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MeOut:
    return MeOut(
        **user_out(db, current_user).model_dump(),
        permissions=sorted(ROLE_PERMISSIONS.get(current_user.role, set())),
    )


@app.get("/api/dashboard/stats", response_model=DashboardStats)
def dashboard_stats(
    owner_id: Optional[int] = Query(default=None, ge=1),
    current_user: User = Depends(require_permission(PERMISSION_DASHBOARD_OWN)),
    db: Session = Depends(get_db),
) -> DashboardStats:
    scoped_owner = scoped_owner_id(owner_id, current_user)

    inquiry_statement = select(func.count(Inquiry.id))
    follow_up_statement = select(func.count(FollowUpTask.id)).where(
        FollowUpTask.status.in_(["PENDING", "OVERDUE"])
    )
    won_statement = select(func.count(SalesPipeline.id)).join(
        Inquiry, SalesPipeline.inquiry_id == Inquiry.id
    ).where(SalesPipeline.stage == "WON")
    if scoped_owner is None:
        customer_statement = select(func.count(Customer.id))
    else:
        inquiry_statement = inquiry_statement.where(Inquiry.owner_id == scoped_owner)
        follow_up_statement = follow_up_statement.where(FollowUpTask.owner_id == scoped_owner)
        won_statement = won_statement.where(Inquiry.owner_id == scoped_owner)
        customer_statement = select(func.count(func.distinct(Inquiry.customer_id))).where(
            Inquiry.owner_id == scoped_owner,
            Inquiry.customer_id.is_not(None),
        )

    return DashboardStats(
        inquiry_count=db.scalar(inquiry_statement) or 0,
        customer_count=db.scalar(customer_statement) or 0,
        follow_up_count=db.scalar(follow_up_statement) or 0,
        won_count=db.scalar(won_statement) or 0,
    )
@app.get("/api/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    user_id: Optional[int] = Query(default=None, ge=1),
    resource_type: Optional[str] = Query(default=None, max_length=80),
    resource_id: Optional[str] = Query(default=None, max_length=100),
    action: Optional[str] = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(require_permission(PERMISSION_AUDIT_READ)),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    statement = select(AuditLog)
    if current_user.role == "SALES_MANAGER":
        statement = statement.where(
            AuditLog.user.has(User.role.in_(["SALES_MANAGER", "SALES"]))
        )
    if user_id is not None:
        statement = statement.where(AuditLog.user_id == user_id)
    if resource_type:
        statement = statement.where(
            AuditLog.resource_type == resource_type.strip().upper()
        )
    if resource_id:
        statement = statement.where(AuditLog.resource_id == resource_id.strip())
    if action:
        statement = statement.where(AuditLog.action == action.strip().upper())
    logs = list(db.scalars(
        statement.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
    ).all())
    return [
        AuditLogOut(
            id=log.id,
            user_id=log.user_id,
            user=user_summary(log.user) if log.user else None,
            action=log.action,
            resource_type=log.resource_type,
            resource_id=log.resource_id,
            old_value=parse_audit_json(log.old_value),
            new_value=parse_audit_json(log.new_value),
            ip_address=log.ip_address,
            created_at=log.created_at,
        )
        for log in logs
    ]


def ai_usage_metric(key: str, label: str, logs: list[AIUsageLog]) -> AIUsageMetric:
    success_count = sum(log.status == "SUCCESS" for log in logs)
    failed_count = len(logs) - success_count
    return AIUsageMetric(
        key=key,
        label=label,
        calls=len(logs),
        request_tokens=sum(log.request_tokens for log in logs),
        response_tokens=sum(log.response_tokens for log in logs),
        total_tokens=sum(log.total_tokens for log in logs),
        estimated_cost=round(sum(float(log.estimated_cost) for log in logs), 8),
        success_count=success_count,
        failed_count=failed_count,
        success_rate=round(success_count / len(logs) * 100, 2) if logs else 0,
    )


def grouped_ai_usage(
    logs: list[AIUsageLog],
    key_getter,
    label_getter=None,
) -> list[AIUsageMetric]:
    groups: dict[str, list[AIUsageLog]] = {}
    for log in logs:
        key = str(key_getter(log))
        groups.setdefault(key, []).append(log)
    return sorted(
        [
            ai_usage_metric(
                key,
                str(label_getter(key, items) if label_getter else key),
                items,
            )
            for key, items in groups.items()
        ],
        key=lambda item: (-item.total_tokens, item.key),
    )


@app.get("/api/ai/usage", response_model=AIUsageSummary)
def get_ai_usage(
    current_user: User = Depends(require_permission(PERMISSION_DASHBOARD_OWN)),
    db: Session = Depends(get_db),
) -> AIUsageSummary:
    now = utc_now()
    month_start = datetime(now.year, now.month, 1)
    statement = select(AIUsageLog).where(AIUsageLog.created_at >= month_start)
    if current_user.role == "SALES":
        statement = statement.where(AIUsageLog.user_id == current_user.id)
    elif current_user.role == "SALES_MANAGER":
        statement = statement.where(
            AIUsageLog.user_id.in_(
                select(User.id).where(User.role.in_(["SALES_MANAGER", "SALES"]))
            )
        )
    logs = list(db.scalars(statement.order_by(AIUsageLog.created_at)).all())
    today = now.date()
    today_logs = [log for log in logs if log.created_at.date() == today]

    def user_label(key: str, _items: list[AIUsageLog]) -> str:
        if key == "system":
            return "System"
        user = db.get(User, int(key))
        return (user.display_name or user.username) if user else f"User {key}"

    return AIUsageSummary(
        today=ai_usage_metric("today", "Today", today_logs),
        month=ai_usage_metric("month", "This month", logs),
        by_model=grouped_ai_usage(logs, lambda log: log.model),
        by_task=grouped_ai_usage(logs, lambda log: log.task_type),
        by_user=grouped_ai_usage(
            logs,
            lambda log: log.user_id if log.user_id is not None else "system",
            user_label,
        ),
    )


@app.get("/api/ai/models", response_model=list[AIModelConfigOut])
def get_ai_model_configs(
    task_type: Optional[str] = Query(default=None, max_length=40),
    current_user: User = Depends(require_permission(PERMISSION_DASHBOARD_OWN)),
    db: Session = Depends(get_db),
) -> list[AIModelConfig]:
    statement = select(AIModelConfig).where(AIModelConfig.enabled.is_(True))
    if task_type:
        statement = statement.where(AIModelConfig.task_type == task_type.strip().lower())
    return list(db.scalars(
        statement.order_by(AIModelConfig.task_type, AIModelConfig.model_name)
    ).all())


@app.get("/api/users", response_model=list[UserOut])
def list_users(
    search: str = Query(default="", max_length=200),
    role: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_permission(PERMISSION_USERS_READ)
    ),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    statement = select(User)
    if role:
        normalized_role = role.strip().upper()
        if normalized_role not in USER_ROLES:
            raise HTTPException(status_code=422, detail="Invalid user role.")
        statement = statement.where(User.role == normalized_role)
    if status:
        normalized_status = status.strip().upper()
        if normalized_status not in USER_STATUSES:
            raise HTTPException(status_code=422, detail="Invalid user status.")
        statement = statement.where(User.status == normalized_status)
    if search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(
            User.username.ilike(pattern),
            User.display_name.ilike(pattern),
            User.email.ilike(pattern),
        ))
    users = db.scalars(
        statement.order_by(User.created_at, User.id)
    ).all()
    return [user_out(db, item) for item in users]


@app.post("/api/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    current_user: User = Depends(
        require_permission(PERMISSION_USERS_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> UserOut:
    username = payload.username.strip().lower()
    email = payload.email.strip().lower()
    duplicate = db.scalar(
        select(User.id).where(or_(
            func.lower(User.username) == username,
            func.lower(User.email) == email,
        )).limit(1)
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="Username or email already exists.",
        )
    user = User(
        username=username,
        display_name=payload.display_name.strip(),
        email=email,
        role=payload.role,
        status=payload.status,
        password_hash=hash_password(payload.password),
        token_version=0,
    )
    db.add(user)
    try:
        db.flush()
        record_audit(
            db,
            current_user,
            "USER_CREATE",
            "USER",
            user.id,
            after_data=model_snapshot(
                user,
                ("username", "display_name", "email", "role", "status"),
            ),
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Username or email already exists.",
        ) from exc
    db.refresh(user)
    return user_out(db, user)


@app.patch("/api/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_USERS_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Sales user not found.")
    changes = payload.model_dump(exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="User fields cannot be null.")
    before = model_snapshot(
        user,
        ("username", "display_name", "email", "role", "status", "token_version"),
    )
    if "username" in changes:
        changes["username"] = changes["username"].strip().lower()
    if "email" in changes:
        changes["email"] = changes["email"].strip().lower()
    if "display_name" in changes:
        changes["display_name"] = changes["display_name"].strip()
    if "username" in changes or "email" in changes:
        duplicate_filters = []
        if "username" in changes:
            duplicate_filters.append(
                func.lower(User.username) == changes["username"]
            )
        if "email" in changes:
            duplicate_filters.append(
                func.lower(User.email) == changes["email"]
            )
        duplicate = db.scalar(
            select(User.id).where(
                User.id != user.id,
                or_(*duplicate_filters),
            ).limit(1)
        )
        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="Username or email already exists.",
            )
    password = changes.pop("password", None)
    if user.role == "ADMIN" and (
        changes.get("status") == "DISABLED"
        or ("role" in changes and changes["role"] != "ADMIN")
    ):
        active_admins = db.scalar(select(func.count(User.id)).where(
            User.role == "ADMIN",
            User.status == "ACTIVE",
        )) or 0
        if user.status == "ACTIVE" and active_admins <= 1:
            raise HTTPException(
                status_code=409,
                detail="The last active ADMIN cannot be disabled or demoted.",
            )
    security_changed = bool(password) or any(
        field in changes for field in ("role", "status")
    )
    if password:
        user.password_hash = hash_password(password)
    for field, value in changes.items():
        setattr(user, field, value)
    if security_changed:
        user.token_version += 1
    user.updated_at = utc_now()
    try:
        record_audit(
            db,
            current_user,
            (
                "USER_DISABLE"
                if changes.get("status") == "DISABLED" and before["status"] != "DISABLED"
                else "USER_UPDATE"
            ),
            "USER",
            user.id,
            before_data=before,
            after_data=model_snapshot(
                user,
                (
                    "username",
                    "display_name",
                    "email",
                    "role",
                    "status",
                    "token_version",
                ),
            ),
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Username or email already exists.",
        ) from exc
    db.refresh(user)
    return user_out(db, user)


@app.get("/api/my-work", response_model=MyWorkOut)
def get_my_work(
    user_id: Optional[int] = Query(default=None, ge=1),
    current_user: User = Depends(
        require_permission(PERMISSION_DASHBOARD_OWN)
    ),
    db: Session = Depends(get_db),
) -> MyWorkOut:
    target_id = user_id if user_id is not None else current_user.id
    if current_user.role == "SALES" and target_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="SALES users can only access their own work.",
        )
    owner = db.get(User, target_id)
    if owner is None:
        raise HTTPException(status_code=404, detail="Sales user not found.")
    if owner.status != "ACTIVE":
        raise HTTPException(status_code=403, detail="Sales user is disabled.")

    inquiries = list(db.scalars(
        select(Inquiry)
        .where(
            Inquiry.owner_id == owner.id,
            Inquiry.status != "CLOSED",
        )
        .order_by(Inquiry.sla_deadline, Inquiry.created_at.desc())
    ).all())
    tasks = list(db.scalars(
        select(FollowUpTask)
        .where(
            FollowUpTask.owner_id == owner.id,
            FollowUpTask.status.in_(["PENDING", "OVERDUE"]),
        )
        .order_by(FollowUpTask.due_date, FollowUpTask.id.desc())
    ).all())
    overdue_tasks = sum(task.status == "OVERDUE" for task in tasks)
    overdue_sla = sum(
        inquiry_sla_status(inquiry) == "OVERDUE"
        and inquiry.status not in {"REPLIED", "CLOSED"}
        for inquiry in inquiries
    )
    return MyWorkOut(
        owner=user_summary(owner),
        summary=MyWorkSummary(
            my_inquiries=len(inquiries),
            pending_follow_ups=sum(task.status == "PENDING" for task in tasks),
            overdue_follow_ups=overdue_tasks,
            sla_overdue=overdue_sla,
        ),
        inquiries=[inquiry_list_out(item) for item in inquiries],
        follow_up_tasks=[follow_up_out(item) for item in tasks],
    )


@app.get("/api/inquiries/{inquiry_id}/pipeline-history", response_model=list[PipelineStageHistoryOut])
def get_pipeline_history(
    inquiry_id: int,
    current_user: User = Depends(require_permission(PERMISSION_INQUIRIES_READ_OWN)),
    db: Session = Depends(get_db),
) -> list[PipelineStageHistory]:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    return list(db.scalars(
        select(PipelineStageHistory).join(
            SalesPipeline, PipelineStageHistory.pipeline_id == SalesPipeline.id
        ).where(SalesPipeline.inquiry_id == inquiry_id).order_by(PipelineStageHistory.changed_at)
    ).all())


@app.post("/api/inquiries/{inquiry_id}/pipeline", response_model=SalesPipelineOut, status_code=201)
def create_pipeline_entry(
    inquiry_id: int,
    payload: SalesPipelineCreate,
    current_user: User = Depends(require_permission(PERMISSION_INQUIRIES_UPDATE_OWN)),
    db: Session = Depends(get_db),
) -> SalesPipeline:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    if inquiry.customer_id is None:
        raise HTTPException(status_code=422, detail="A customer is required for pipeline tracking.")
    if db.scalar(select(SalesPipeline.id).where(SalesPipeline.inquiry_id == inquiry_id)):
        raise HTTPException(status_code=409, detail="Pipeline entry already exists.")
    record = SalesPipeline(
        customer_id=inquiry.customer_id, inquiry_id=inquiry.id, stage=payload.stage
    )
    db.add(record); db.flush()
    log_pipeline_change(db, record, current_user, "", record.stage, payload.change_reason)
    record_audit(db, current_user, "PIPELINE_CREATE", "SALES_PIPELINE", record.id,
                 after_data={"inquiry_id": inquiry.id, "stage": record.stage})
    db.commit(); db.refresh(record)
    return record


@app.get("/api/inquiries/{inquiry_id}/pipeline", response_model=SalesPipelineOut)
def get_pipeline_entry(
    inquiry_id: int,
    current_user: User = Depends(require_permission(PERMISSION_INQUIRIES_READ_OWN)),
    db: Session = Depends(get_db),
) -> SalesPipeline:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    record = db.scalar(select(SalesPipeline).where(SalesPipeline.inquiry_id == inquiry_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Pipeline entry not found.")
    return record


@app.patch("/api/inquiries/{inquiry_id}/pipeline", response_model=SalesPipelineOut)
def update_pipeline_entry(
    inquiry_id: int,
    payload: SalesPipelineUpdate,
    current_user: User = Depends(require_permission(PERMISSION_INQUIRIES_UPDATE_OWN)),
    db: Session = Depends(get_db),
) -> SalesPipeline:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    record = db.scalar(select(SalesPipeline).where(SalesPipeline.inquiry_id == inquiry_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Pipeline entry not found.")
    previous = record.stage
    record.stage = payload.stage
    if previous != record.stage:
        log_pipeline_change(db, record, current_user, previous, record.stage, payload.change_reason)
    record_audit(db, current_user, "PIPELINE_STAGE_UPDATE", "SALES_PIPELINE", record.id,
                 before_data={"stage": previous}, after_data={"stage": record.stage})
    db.commit(); db.refresh(record)
    return record


@app.get("/api/customers", response_model=list[CustomerOut])
def list_customers(
    current_user: User = Depends(
        require_permission(PERMISSION_CUSTOMERS_READ_OWN)
    ),
    db: Session = Depends(get_db),
) -> list[CustomerOut]:
    statement = select(Customer)
    if current_user.role == "SALES":
        statement = statement.where(
            Customer.inquiries.any(Inquiry.owner_id == current_user.id)
        )
    customers = db.scalars(
        statement.order_by(Customer.created_at.desc())
    ).all()
    dates = last_contact_dates(db, [item.id for item in customers])
    return [
        CustomerOut(
            id=item.id, company_name=item.company_name, contact_name=item.contact_name,
            email=item.email, country=item.country, status=item.status,
            last_contact_at=dates[item.id].strftime("%Y-%m-%d") if dates.get(item.id) else "",
        )
        for item in customers
    ]


@app.patch("/api/customers/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int,
    payload: CustomerUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CustomerOut:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    if current_user.role == "SALES" and not db.scalar(
        select(Inquiry.id)
        .where(
            Inquiry.customer_id == customer.id,
            Inquiry.owner_id == current_user.id,
        )
        .limit(1)
    ):
        raise HTTPException(
            status_code=403,
            detail="SALES users can only update their own customers.",
        )
    changes = payload.model_dump(exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Customer fields cannot be null.")
    before = model_snapshot(
        customer,
        ("company_name", "contact_name", "email", "country", "status"),
    )
    for field, value in changes.items():
        normalized = value.strip() if isinstance(value, str) else value
        if field == "email":
            normalized = normalized.lower()
            duplicate = db.scalar(
                select(Customer.id)
                .where(
                    func.lower(Customer.email) == normalized,
                    Customer.id != customer.id,
                )
                .limit(1)
            )
            if duplicate:
                raise HTTPException(
                    status_code=409,
                    detail="Customer email already exists.",
                )
        setattr(customer, field, normalized)
    record_audit(
        db,
        current_user,
        "CUSTOMER_UPDATE",
        "CUSTOMER",
        customer.id,
        before_data=before,
        after_data=model_snapshot(
            customer,
            ("company_name", "contact_name", "email", "country", "status"),
        ),
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Customer email already exists.",
        ) from exc
    db.refresh(customer)
    last_contact = last_contact_dates(db, [customer.id]).get(customer.id)
    return CustomerOut(
        id=customer.id,
        company_name=customer.company_name,
        contact_name=customer.contact_name,
        email=customer.email,
        country=customer.country,
        status=customer.status,
        last_contact_at=last_contact.strftime("%Y-%m-%d") if last_contact else "",
    )


@app.get("/api/replies/pending", response_model=list[PendingReplyOut])
def list_pending_replies(
    current_user: User = Depends(
        require_permission(PERMISSION_REPLIES_APPROVE)
    ),
    db: Session = Depends(get_db),
) -> list[PendingReplyOut]:
    statement = select(ReplyHistory).where(
        ReplyHistory.status.in_(["DRAFT", "REVIEWING"])
    )
    replies = db.scalars(
        statement.order_by(ReplyHistory.created_at.desc(), ReplyHistory.id.desc())
    ).all()
    return [pending_reply_out(db, item) for item in replies]


@app.post("/api/replies/validate", response_model=ReplyValidationOut)
def validate_reply_draft(
    payload: ReplyValidationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_permission(PERMISSION_REPLIES_DRAFT_OWN)
    ),
) -> ReplyValidationOut:
    result = validate_reply(
        payload.subject,
        payload.body,
        shared_knowledge.validate_sources(db, [item.model_dump() for item in payload.knowledge_sources]),
    )
    return ReplyValidationOut(
        risk_level=result["risk_level"],
        warnings=result["warnings"],
    )


@app.patch(
    "/api/replies/{reply_id}/review",
    response_model=ReplyReviewOut,
)
def review_reply(
    reply_id: int,
    payload: ReplyReviewRequest,
    current_user: User = Depends(
        require_permission(PERMISSION_REPLIES_APPROVE)
    ),
    db: Session = Depends(get_db),
) -> ReplyReviewOut:
    reply = db.get(ReplyHistory, reply_id)
    if not reply:
        raise HTTPException(status_code=404, detail="Reply draft not found.")
    before = model_snapshot(
        reply,
        ("status", "reviewed_at", "reviewed_by", "review_note", "risk_level"),
    )
    target_status = payload.status.upper()
    if target_status == "SENT":
        raise HTTPException(
            status_code=409,
            detail="Email sending is disabled. Approval cannot mark a reply SENT.",
        )
    if target_status not in REPLY_REVIEW_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid review status.")

    sources = parse_knowledge_sources(reply.knowledge_sources)
    if target_status == "APPROVED":
        shared_knowledge.validate_sources(db, sources)
    validation = validate_reply(reply.subject, reply.body, sources)
    reply.risk_level = validation["risk_level"]
    reply.risk_warnings = json.dumps(
        validation["warnings"], ensure_ascii=False
    )
    if target_status == "APPROVED":
        latest_version = db.scalar(
            select(func.max(ReplyHistory.version)).where(
                ReplyHistory.inquiry_id == reply.inquiry_id
            )
        ) or reply.version
        if reply.version != latest_version:
            db.commit()
            raise HTTPException(
                status_code=409,
                detail="Only the latest reply version can be approved.",
            )
        if validation["risk_level"] == "HIGH":
            db.commit()
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "High-risk reply cannot be approved.",
                    "risk_level": validation["risk_level"],
                    "warnings": validation["warnings"],
                },
            )

    reply.status = target_status
    reply.reviewed_at = utc_now()
    reply.reviewed_by = (
        current_user.display_name.strip() or current_user.username
    )
    reply.review_note = payload.review_note.strip()
    conversation_id = None
    record_audit(
        db,
        current_user,
        "REPLY_APPROVE" if target_status == "APPROVED" else "REPLY_REVIEW",
        "REPLY",
        reply.id,
        before_data=before,
        after_data=model_snapshot(
            reply,
            (
                "status",
                "reviewed_at",
                "reviewed_by",
                "review_note",
                "risk_level",
            ),
        ),
    )
    db.commit()
    db.refresh(reply)
    return ReplyReviewOut(
        **reply_out(reply).model_dump(),
        conversation_id=conversation_id,
        warnings=parse_string_list(reply.risk_warnings),
    )


@app.get("/api/products", response_model=list[ProductOut])
def list_products(
    search: str = Query(default="", max_length=200),
    current_user: User = Depends(
        require_permission(PERMISSION_PRODUCTS_READ)
    ),
    db: Session = Depends(get_db),
) -> list[Product]:
    statement = select(Product).order_by(Product.updated_at.desc(), Product.id.desc())
    if search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(*[field.ilike(pattern) for field in PRODUCT_SEARCH_FIELDS]))
    return list(db.scalars(statement).all())


@app.get("/api/products/knowledge-completeness", response_model=list[ProductCompletenessOut])
def product_knowledge_completeness(
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    return [calculate_product_completeness(db, product) for product in db.scalars(select(Product).order_by(Product.id)).all()]


@app.post("/api/products/{product_id}/marketing/generate", response_model=ProductMarketingContentOut)
def generate_product_marketing(
    product_id: int, payload: ProductMarketingGenerateRequest,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> dict:
    product = db.get(Product, product_id)
    if not product: raise HTTPException(status_code=404, detail="Product not found.")
    rag = retrieve_knowledge(
        db, f"{product.product_name} {product.model_number} {product.category}",
        limit=3, category="product", mode="hybrid", user_id=current_user.id,
    ) if payload.include_rag else []
    record = generate_marketing_content(db, product, payload.content_type, payload.language.lower(), current_user.id, rag)
    return marketing_content_values(record)


@app.get("/api/products/{product_id}/marketing", response_model=list[ProductMarketingContentOut])
def get_product_marketing(
    product_id: int,
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    if not db.get(Product, product_id): raise HTTPException(status_code=404, detail="Product not found.")
    records = db.scalars(select(ProductMarketingContent).where(ProductMarketingContent.product_id == product_id).order_by(ProductMarketingContent.content_type, ProductMarketingContent.language, ProductMarketingContent.version.desc())).all()
    return [marketing_content_values(record) for record in records]


@app.put("/api/product-marketing/contents/{content_id}", response_model=ProductMarketingContentOut)
def update_marketing_content(
    content_id: int, payload: ProductMarketingUpdate,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> dict:
    original = db.get(ProductMarketingContent, content_id)
    if not original: raise HTTPException(status_code=404, detail="Marketing content not found.")
    if not payload.model_dump(exclude_unset=True): raise HTTPException(status_code=422, detail="No content changes supplied.")
    try:
        record = append_content_version(db, original, current_user.id, payload.title, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return marketing_content_values(record)


@app.post("/api/products/{product_id}/knowledge/generate", response_model=ProductKnowledgeProfileOut)
def generate_product_knowledge(
    product_id: int,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> dict:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    profile = generate_product_profile(db, product, current_user.id)
    if not db.scalar(select(ProductFAQ.id).where(ProductFAQ.product_id == product.id).limit(1)):
        generate_product_faqs(db, product, current_user.id)
        db.refresh(profile)
    completeness = calculate_product_completeness(db, product)
    profile.faq_count = completeness["faq_count"]
    profile.completeness_score = completeness["score"]
    db.commit(); db.refresh(profile)
    return profile_values(profile)


@app.get("/api/products/{product_id}/knowledge", response_model=ProductKnowledgeProfileOut)
def get_product_knowledge(
    product_id: int,
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> dict:
    profile = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product_id))
    if not profile:
        raise HTTPException(status_code=404, detail="Product knowledge profile not found.")
    return profile_values(profile)


@app.patch("/api/products/{product_id}/knowledge", response_model=ProductKnowledgeProfileOut)
def update_product_knowledge(
    product_id: int, payload: ProductKnowledgeProfileUpdate,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> dict:
    profile = db.scalar(select(ProductKnowledgeProfile).where(ProductKnowledgeProfile.product_id == product_id))
    if not profile:
        raise HTTPException(status_code=404, detail="Product knowledge profile not found.")
    old = profile_values(profile)
    values = payload.model_dump(exclude_unset=True)
    for field in ("selling_points", "applications", "target_markets", "customer_types"):
        if field in values:
            values[field] = json.dumps(values[field], ensure_ascii=False)
    for field, value in values.items():
        setattr(profile, field, value)
    db.flush()
    db.add(ProductKnowledgeAudit(
        product_id=product_id, action="UPDATE", old_value=json.dumps(old, ensure_ascii=False, default=str),
        new_value=json.dumps(profile_values(profile), ensure_ascii=False, default=str), operator_id=current_user.id,
    ))
    db.commit(); db.refresh(profile)
    return profile_values(profile)


@app.get("/api/products/{product_id}/faqs", response_model=list[ProductFAQOut])
def list_product_faqs(
    product_id: int,
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> list[ProductFAQ]:
    if not db.get(Product, product_id):
        raise HTTPException(status_code=404, detail="Product not found.")
    return list(db.scalars(select(ProductFAQ).where(ProductFAQ.product_id == product_id).order_by(ProductFAQ.id)).all())


@app.post("/api/products/{product_id}/faqs", response_model=ProductFAQOut, status_code=201)
def create_product_faq(
    product_id: int, payload: ProductFAQCreate,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> ProductFAQ:
    if not db.get(Product, product_id):
        raise HTTPException(status_code=404, detail="Product not found.")
    source_type = payload.source_type if payload.source_type != "MOCK_AI" else "MANUAL"
    record = ProductFAQ(product_id=product_id, question=payload.question.strip(), answer=payload.answer.strip(), category=payload.category, source_type=source_type)
    db.add(record); db.flush()
    db.add(ProductKnowledgeAudit(product_id=product_id, action="FAQ_CREATE", old_value="{}", new_value=json.dumps({"question": record.question, "category": record.category, "source_type": record.source_type}, ensure_ascii=False), operator_id=current_user.id))
    refresh_profile_stats(db, product_id)
    db.commit(); db.refresh(record)
    return record


@app.patch("/api/product-faqs/{faq_id}", response_model=ProductFAQOut)
def update_product_faq(
    faq_id: int, payload: ProductFAQUpdate,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> ProductFAQ:
    record = db.get(ProductFAQ, faq_id)
    if not record:
        raise HTTPException(status_code=404, detail="Product FAQ not found.")
    old = {"question": record.question, "answer": record.answer, "category": record.category}
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(record, field, value.strip() if isinstance(value, str) else value)
    db.add(ProductKnowledgeAudit(product_id=record.product_id, action="FAQ_UPDATE", old_value=json.dumps(old, ensure_ascii=False), new_value=json.dumps({"question": record.question, "answer": record.answer, "category": record.category}, ensure_ascii=False), operator_id=current_user.id))
    db.commit(); db.refresh(record)
    return record


@app.delete("/api/product-faqs/{faq_id}", status_code=204)
def delete_product_faq(
    faq_id: int,
    current_user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
) -> None:
    record = db.get(ProductFAQ, faq_id)
    if not record:
        raise HTTPException(status_code=404, detail="Product FAQ not found.")
    product_id = record.product_id
    db.add(ProductKnowledgeAudit(product_id=product_id, action="FAQ_DELETE", old_value=json.dumps({"question": record.question, "answer": record.answer, "category": record.category}, ensure_ascii=False), new_value="{}", operator_id=current_user.id))
    db.delete(record); db.flush()
    if product_id is not None:
        refresh_profile_stats(db, product_id)
    db.commit()


@app.get("/api/product-intelligence/hot-products", response_model=list[ProductSalesMetricOut])
def hot_products(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    owner_id = current_user.id if current_user.role == "SALES" else None
    return calculate_product_metrics(db, owner_id)[:limit]


@app.get("/api/product-intelligence/country-products", response_model=list[CountryProductsOut])
def product_countries(
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    owner_id = current_user.id if current_user.role == "SALES" else None
    return country_product_metrics(db, owner_id)


@app.post("/api/product-intelligence/recommend", response_model=list[ProductRecommendationOut])
def product_recommendations(
    payload: ProductRecommendationRequest,
    current_user: User = Depends(require_permission(PERMISSION_PRODUCTS_MATCH)),
    db: Session = Depends(get_db),
) -> list[dict]:
    inquiry = get_inquiry_or_404(db, payload.inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    owner_id = current_user.id if current_user.role == "SALES" else None
    return recommend_products(db, inquiry, owner_id, limit=5)


@app.post("/api/product-intelligence/snapshot", response_model=list[ProductSalesMetricOut])
def snapshot_product_metrics(
    current_user: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
) -> list[dict]:
    save_product_metrics_snapshot(db)
    return calculate_product_metrics(db)


@app.post("/api/products/match", response_model=list[ProductMatchOut])
def match_products(
    payload: ProductMatchRequest,
    current_user: User = Depends(
        require_permission(PERMISSION_PRODUCTS_MATCH)
    ),
    db: Session = Depends(get_db),
) -> list[ProductMatchOut]:
    inquiry = None
    if payload.inquiry_id is not None:
        inquiry = get_inquiry_or_404(db, payload.inquiry_id)
        require_owned_resource(current_user, inquiry.owner_id)
    result = find_product_matches(
        db, inquiry_input(db, inquiry, payload.requirement_text), payload.limit
    )
    if inquiry is not None:
        inquiry.matched_products = json.dumps(
            [item.model_dump() for item in result], ensure_ascii=False
        )
        if result:
            advance_preparation(db, inquiry, "PRODUCT_MATCHED")
        db.commit()
    return result


@app.get("/api/products/{product_id}", response_model=ProductOut)
def get_product(
    product_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_PRODUCTS_READ)
    ),
    db: Session = Depends(get_db),
) -> Product:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    return product


@app.post("/api/products", response_model=ProductOut, status_code=201)
def create_product(
    payload: ProductCreate,
    current_user: User = Depends(
        require_permission(PERMISSION_PRODUCTS_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> Product:
    if db.scalar(select(Product.id).where(func.lower(func.trim(Product.model_number)) == payload.model_number.strip().lower())):
        raise HTTPException(status_code=409, detail="model_number already exists.")
    product = product_from_payload(payload)
    db.add(product)
    db.flush()
    record_audit(
        db,
        current_user,
        "PRODUCT_CREATE",
        "PRODUCT",
        product.id,
        after_data=model_snapshot(
            product,
            ("product_name", "model_number", "category", "material", "moq"),
        ),
    )
    db.commit()
    db.refresh(product)
    return product


@app.put("/api/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_PRODUCTS_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> Product:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    duplicate = db.scalar(select(Product.id).where(
        func.lower(func.trim(Product.model_number)) == payload.model_number.strip().lower(), Product.id != product_id
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="model_number already exists.")
    before = model_snapshot(
        product,
        ("product_name", "model_number", "category", "material", "moq"),
    )
    product_from_payload(payload, product)
    record_audit(
        db,
        current_user,
        "PRODUCT_UPDATE",
        "PRODUCT",
        product.id,
        before_data=before,
        after_data=model_snapshot(
            product,
            ("product_name", "model_number", "category", "material", "moq"),
        ),
    )
    db.commit()
    db.refresh(product)
    return product


@app.delete("/api/products/{product_id}", status_code=204)
def delete_product(
    product_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_PRODUCTS_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> None:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    record_audit(
        db,
        current_user,
        "PRODUCT_DELETE",
        "PRODUCT",
        product.id,
        before_data=model_snapshot(
            product,
            ("product_name", "model_number", "category", "material", "moq"),
        ),
    )
    # Preserve append-only intelligence and knowledge history even on SQLite
    # connections where foreign-key pragmas are controlled by the caller.
    for model in (ProductSalesMetric, ProductKnowledgeProfile, ProductFAQ, ProductKnowledgeAudit, ProductMarketingContent):
        for historical in db.scalars(select(model).where(model.product_id == product.id)).all():
            historical.product_id = None
    db.flush()
    db.delete(product)
    db.commit()


@app.post("/api/inquiries/analyze", response_model=AnalysisOut)
async def analyze_inquiry(
    content: str = Form(""),
    file: Optional[UploadFile] = File(None),
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_CREATE)
    ),
    db: Session = Depends(get_db),
) -> AnalysisOut:
    result = AnalysisOut(
        customer_intent="高意向采购",
        urgency="较高",
        key_requirements=["采购数量：500 件", "需要 CE 认证", "关注交付周期", "希望获取阶梯报价"],
        suggested_reply=(
            "Dear Customer,\n\nThank you for your inquiry. We can supply 500 units with CE certification. "
            "To prepare an accurate quotation, please confirm your destination port and preferred packaging. "
            "Our standard lead time is 15–20 days.\n\nBest regards,\nSales Team"
        ),
        confidence=0.92,
    )
    inquiry = Inquiry(
        content=content or f"附件询盘：{file.filename if file else '未命名'}",
        source="upload" if file else "manual",
        status="ANALYZED",
        analysis_result=json.dumps(result.model_dump(), ensure_ascii=False),
        owner_id=current_user.id if current_user.role == "SALES" else None,
        sla_deadline=utc_now() + timedelta(hours=SLA_HOURS),
    )
    db.add(inquiry)
    db.flush()
    enqueue_task(
        db,
        "AI_ANALYSIS",
        {"inquiry_id": inquiry.id},
        completed_result={
            "inquiry_id": inquiry.id,
            "analysis": result.model_dump(),
            "execution": "inline_mock",
        },
    )
    record_audit(
        db,
        current_user,
        "INQUIRY_CREATE",
        "INQUIRY",
        inquiry.id,
        after_data=model_snapshot(
            inquiry, ("source", "status", "owner_id", "sla_deadline")
        ),
    )
    db.commit()
    return result


@app.post("/api/inquiry/analyze", response_model=InquiryAIAnalysisOut)
def analyze_inquiry_with_ai(
    payload: InquiryAnalysisRequest,
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_CREATE)
    ),
    db: Session = Depends(get_db),
) -> InquiryAIAnalysisOut:
    try:
        analysis = analyze_with_usage(db, payload.inquiry_text, current_user.id)
    except ValueError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AIServiceError as exc:
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    inquiry = Inquiry(
        content=payload.inquiry_text,
        source="ai_service",
        status="ANALYZED",
        analysis_result=json.dumps(analysis, ensure_ascii=False),
        owner_id=current_user.id if current_user.role == "SALES" else None,
        sla_deadline=utc_now() + timedelta(hours=SLA_HOURS),
    )
    db.add(inquiry)
    db.flush()
    enqueue_task(
        db,
        "AI_ANALYSIS",
        {"inquiry_id": inquiry.id},
        completed_result={
            "inquiry_id": inquiry.id,
            "analysis": analysis,
            "execution": "inline",
        },
    )
    record_audit(
        db,
        current_user,
        "INQUIRY_CREATE",
        "INQUIRY",
        inquiry.id,
        after_data=model_snapshot(
            inquiry, ("source", "status", "owner_id", "sla_deadline")
        ),
    )
    db.commit()
    return InquiryAIAnalysisOut(**analysis)


@app.post("/api/reply/generate", response_model=ReplyGenerateOut)
def generate_reply(
    payload: ReplyGenerateRequest,
    current_user: User = Depends(
        require_permission(PERMISSION_REPLIES_DRAFT_OWN)
    ),
    db: Session = Depends(get_db),
) -> ReplyGenerateOut:
    inquiry = None
    if payload.inquiry_id is not None:
        inquiry = get_inquiry_or_404(db, payload.inquiry_id)
        require_owned_resource(current_user, inquiry.owner_id)
    matched_products = hydrate_product_matches(db, payload.matched_products)
    try:
        result = generate_sales_reply(
            db,
            inquiry_input(db, inquiry, payload.inquiry_text),
            matched_products,
            payload.reply_type,
            payload.language,
            payload.tone,
            current_user.id,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    reply = None
    if inquiry is not None:
        inquiry.matched_products = json.dumps(matched_products, ensure_ascii=False)
        reply = save_reply_history(
            db,
            inquiry,
            subject=result["subject"],
            body=result["body"],
            reply_type=payload.reply_type,
            created_by=(
                "AI Assistant for "
                f"{current_user.display_name.strip() or current_user.username}"
            ),
            knowledge_sources=result.get("knowledge_sources", []),
            product_knowledge_sources=result.get("product_knowledge_sources", []),
            commit=False,
        )
        record_audit(
            db,
            current_user,
            "REPLY_DRAFT_CREATE",
            "REPLY",
            reply.id,
            after_data=model_snapshot(
                reply,
                (
                    "inquiry_id",
                    "subject",
                    "reply_type",
                    "version",
                    "status",
                    "risk_level",
                ),
            ),
        )
        db.commit()
        db.refresh(reply)
    return ReplyGenerateOut(
        **result,
        reply_id=reply.id if reply else None,
        version=reply.version if reply else None,
    )


@app.post("/api/inquiries", response_model=InquiryListOut, status_code=201)
def create_inquiry(
    payload: InquiryCreate,
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_CREATE)
    ),
    db: Session = Depends(get_db),
) -> InquiryListOut:
    if payload.customer_id is not None:
        require_customer_scope(db, current_user, payload.customer_id)
    if not payload.content.strip():
        raise HTTPException(status_code=422, detail="请输入询盘内容")
    created_at = utc_now()
    inquiry = Inquiry(
        customer_id=payload.customer_id,
        owner_id=current_user.id if current_user.role == "SALES" else None,
        content=payload.content.strip(),
        source=payload.source.strip() or "manual",
        status="NEW",
        created_at=created_at,
        sla_deadline=created_at + timedelta(hours=SLA_HOURS),
    )
    db.add(inquiry)
    db.flush()
    enqueue_task(db, "AI_ANALYSIS", {"inquiry_id": inquiry.id})
    record_audit(
        db,
        current_user,
        "INQUIRY_CREATE",
        "INQUIRY",
        inquiry.id,
        after_data=model_snapshot(
            inquiry,
            ("customer_id", "source", "status", "owner_id", "sla_deadline"),
        ),
    )
    db.commit()
    db.refresh(inquiry)
    return inquiry_list_out(inquiry)


@app.get("/api/inquiries", response_model=list[InquiryListOut])
def list_inquiries(
    search: str = Query(default="", max_length=200),
    status: Optional[str] = Query(default=None),
    scope: str = Query(default="", pattern="^(|open|won)$"),
    source: str = Query(default="", pattern="^(|website|email|manual|ai_service)$"),
    customer_id: Optional[int] = Query(default=None, ge=1),
    owner_id: Optional[int] = Query(default=None, ge=1),
    unassigned: bool = Query(default=False),
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_READ_OWN)
    ),
    db: Session = Depends(get_db),
) -> list[InquiryListOut]:
    scoped_owner = scoped_owner_id(owner_id, current_user)
    if current_user.role == "SALES" and unassigned:
        raise HTTPException(
            status_code=403,
            detail="SALES users cannot access unassigned inquiries.",
        )
    statement = select(Inquiry).order_by(Inquiry.created_at.desc(), Inquiry.id.desc())
    if source:
        statement = statement.where(Inquiry.source == source)
    if unassigned:
        statement = statement.where(Inquiry.owner_id.is_(None))
    elif scoped_owner is not None:
        statement = statement.where(Inquiry.owner_id == scoped_owner)
    if customer_id is not None:
        statement = statement.where(Inquiry.customer_id == customer_id)
    if scope == "won":
        statement = statement.join(SalesPipeline, SalesPipeline.inquiry_id == Inquiry.id).where(SalesPipeline.stage == "WON")
    elif scope == "open":
        statement = statement.where(Inquiry.first_response_at.is_(None),
                                    Inquiry.status.notin_(("CLOSED", "REPLIED", "FOLLOW_UP")))
    if status:
        normalized_status = status.upper()
        if normalized_status not in INQUIRY_STATUSES:
            raise HTTPException(status_code=422, detail="Invalid inquiry status.")
        statement = statement.where(Inquiry.status == normalized_status)
    if search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(or_(
            Inquiry.content.ilike(pattern),
            Inquiry.analysis_result.ilike(pattern),
            Inquiry.customer.has(or_(
                Customer.company_name.ilike(pattern),
                Customer.contact_name.ilike(pattern),
                Customer.email.ilike(pattern),
                Customer.country.ilike(pattern),
            )),
        ))
    return [inquiry_list_out(item) for item in db.scalars(statement).all()]


@app.get("/api/inquiries/{inquiry_id}", response_model=InquiryDetailOut)
def get_inquiry(
    inquiry_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_READ_OWN)
    ),
    db: Session = Depends(get_db),
) -> InquiryDetailOut:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    replies = db.scalars(
        select(ReplyHistory)
        .where(ReplyHistory.inquiry_id == inquiry.id)
        .order_by(ReplyHistory.version.desc())
    ).all()
    base = inquiry_list_out(inquiry).model_dump()
    return InquiryDetailOut(
        **base,
        analysis_result=parse_json_object(inquiry.analysis_result),
        matched_products=parse_json_list(inquiry.matched_products),
        replies=[reply_out(item) for item in replies],
    )


@app.patch("/api/inquiries/{inquiry_id}/owner", response_model=InquiryListOut)
def update_inquiry_owner(
    inquiry_id: int,
    payload: InquiryOwnerUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_ASSIGN)
    ),
    db: Session = Depends(get_db),
) -> InquiryListOut:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    before = model_snapshot(inquiry, ("owner_id",))
    if payload.owner_id is not None:
        get_assignable_user(db, payload.owner_id)
    inquiry.owner_id = payload.owner_id
    unfinished_tasks = db.scalars(
        select(FollowUpTask).where(
            FollowUpTask.inquiry_id == inquiry.id,
            FollowUpTask.status.in_(["PENDING", "OVERDUE"]),
        )
    ).all()
    for task in unfinished_tasks:
        task.owner_id = payload.owner_id
    record_audit(
        db,
        current_user,
        "INQUIRY_ASSIGN",
        "INQUIRY",
        inquiry.id,
        before_data=before,
        after_data={"owner_id": payload.owner_id},
    )
    db.commit()
    db.refresh(inquiry)
    return inquiry_list_out(inquiry)


@app.post(
    "/api/inquiries/{inquiry_id}/analyze",
    response_model=InquiryAIAnalysisOut,
)
def analyze_existing_inquiry(
    inquiry_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_UPDATE_OWN)
    ),
    db: Session = Depends(get_db),
) -> InquiryAIAnalysisOut:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    try:
        analysis = analyze_with_usage(db, inquiry_input(db, inquiry, inquiry.content), current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AIServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    inquiry.analysis_result = json.dumps(analysis, ensure_ascii=False)
    advance_preparation(db, inquiry, "ANALYZED")
    enqueue_task(
        db,
        "AI_ANALYSIS",
        {"inquiry_id": inquiry.id},
        deduplicate=False,
        completed_result={
            "inquiry_id": inquiry.id,
            "analysis": analysis,
            "execution": "inline",
        },
    )
    record_audit(
        db,
        current_user,
        "INQUIRY_ANALYZE",
        "INQUIRY",
        inquiry.id,
        after_data={"status": inquiry.status},
    )
    db.commit()
    return InquiryAIAnalysisOut(**analysis)


@app.patch("/api/inquiries/{inquiry_id}/status", response_model=InquiryListOut)
def update_inquiry_status(
    inquiry_id: int,
    payload: InquiryStatusUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_INQUIRIES_UPDATE_OWN)
    ),
    db: Session = Depends(get_db),
) -> InquiryListOut:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    before = model_snapshot(inquiry, ("status", "first_response_at"))
    inquiry.status = payload.status
    if payload.status == "REPLY_DRAFTED":
        ensure_default_follow_up_task(db, inquiry)
    if payload.status == "REPLIED" and inquiry.first_response_at is None:
        inquiry.first_response_at = utc_now()
    record_audit(
        db,
        current_user,
        "INQUIRY_STATUS_UPDATE",
        "INQUIRY",
        inquiry.id,
        before_data=before,
        after_data=model_snapshot(
            inquiry, ("status", "first_response_at")
        ),
    )
    db.commit()
    db.refresh(inquiry)
    return inquiry_list_out(inquiry)


@app.get(
    "/api/inquiries/{inquiry_id}/replies",
    response_model=list[ReplyHistoryOut],
)
def list_inquiry_replies(
    inquiry_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_REPLIES_DRAFT_OWN)
    ),
    db: Session = Depends(get_db),
) -> list[ReplyHistoryOut]:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    replies = db.scalars(
        select(ReplyHistory)
        .where(ReplyHistory.inquiry_id == inquiry_id)
        .order_by(ReplyHistory.version.desc())
    ).all()
    return [reply_out(item) for item in replies]


@app.post(
    "/api/inquiries/{inquiry_id}/replies",
    response_model=ReplyHistoryOut,
    status_code=201,
)
def create_inquiry_reply(
    inquiry_id: int,
    payload: ReplyHistoryCreate,
    current_user: User = Depends(
        require_permission(PERMISSION_REPLIES_DRAFT_OWN)
    ),
    db: Session = Depends(get_db),
) -> ReplyHistoryOut:
    inquiry = get_inquiry_or_404(db, inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    reply = save_reply_history(
        db,
        inquiry,
        subject=payload.subject.strip(),
        body=payload.body.strip(),
        reply_type=payload.reply_type.strip() or "initial",
        created_by=current_user.display_name.strip() or current_user.username,
        knowledge_sources=[item.model_dump() for item in payload.knowledge_sources],
        commit=False,
    )
    record_audit(
        db,
        current_user,
        "REPLY_DRAFT_CREATE",
        "REPLY",
        reply.id,
        after_data=model_snapshot(
            reply,
            (
                "inquiry_id",
                "subject",
                "reply_type",
                "version",
                "status",
                "risk_level",
            ),
        ),
    )
    db.commit()
    db.refresh(reply)
    return reply_out(reply)


@app.get("/api/follow-ups", response_model=list[FollowUpOut])
def list_follow_ups(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    owner_id: Optional[int] = Query(default=None, ge=1),
    unassigned: bool = Query(default=False),
    sort_by: str = Query(default="due_date"),
    sort_order: str = Query(default="asc"),
    current_user: User = Depends(
        require_permission(PERMISSION_FOLLOW_UPS_MANAGE_OWN)
    ),
    db: Session = Depends(get_db),
) -> list[FollowUpOut]:
    scoped_owner = scoped_owner_id(owner_id, current_user)
    if current_user.role == "SALES" and unassigned:
        raise HTTPException(
            status_code=403,
            detail="SALES users cannot access unassigned tasks.",
        )
    if status and status.upper() not in {"PENDING", "COMPLETED", "OVERDUE"}:
        raise HTTPException(status_code=422, detail="Invalid follow-up status.")
    if priority and priority.upper() not in {"HIGH", "MEDIUM", "LOW"}:
        raise HTTPException(status_code=422, detail="Invalid follow-up priority.")
    if sort_by not in {"due_date", "created_at", "priority", "status"}:
        raise HTTPException(status_code=422, detail="Invalid sort field.")
    if sort_order.lower() not in {"asc", "desc"}:
        raise HTTPException(status_code=422, detail="Invalid sort order.")

    statement = select(FollowUpTask)
    if unassigned:
        statement = statement.where(FollowUpTask.owner_id.is_(None))
    elif scoped_owner is not None:
        statement = statement.where(FollowUpTask.owner_id == scoped_owner)
    if status:
        statement = statement.where(FollowUpTask.status == status.upper())
    if priority:
        statement = statement.where(FollowUpTask.priority == priority.upper())

    if sort_by == "priority":
        sort_column = case(
            (FollowUpTask.priority == "HIGH", 1),
            (FollowUpTask.priority == "MEDIUM", 2),
            else_=3,
        )
    else:
        sort_column = getattr(FollowUpTask, sort_by)
    statement = statement.order_by(
        sort_column.desc() if sort_order.lower() == "desc" else sort_column.asc(),
        FollowUpTask.id.desc(),
    )
    return [follow_up_out(item) for item in db.scalars(statement).all()]


@app.get("/api/follow-ups/{task_id}", response_model=FollowUpOut)
def get_follow_up(
    task_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_FOLLOW_UPS_MANAGE_OWN)
    ),
    db: Session = Depends(get_db),
) -> FollowUpOut:
    task = db.get(FollowUpTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Follow-up task not found.")
    require_owned_resource(current_user, task.owner_id)
    return follow_up_out(task)


@app.post("/api/follow-ups", response_model=FollowUpOut, status_code=201)
def create_follow_up(
    payload: FollowUpCreate,
    current_user: User = Depends(
        require_permission(PERMISSION_FOLLOW_UPS_MANAGE_OWN)
    ),
    db: Session = Depends(get_db),
) -> FollowUpOut:
    inquiry = get_inquiry_or_404(db, payload.inquiry_id)
    require_owned_resource(current_user, inquiry.owner_id)
    owner_id = payload.owner_id if payload.owner_id is not None else inquiry.owner_id
    if current_user.role == "SALES":
        if owner_id is not None and owner_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="SALES users can only create their own tasks.",
            )
        owner_id = current_user.id
    if owner_id is not None:
        get_assignable_user(db, owner_id)
    task = FollowUpTask(
        inquiry_id=inquiry.id,
        owner_id=owner_id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        priority=payload.priority,
        status=payload.status,
        due_date=naive_utc(payload.due_date),
        completed_at=utc_now() if payload.status == "COMPLETED" else None,
    )
    db.add(task)
    db.flush()
    if task.status != "COMPLETED":
        enqueue_task(
            db,
            "FOLLOW_UP_CHECK",
            {"inquiry_id": inquiry.id},
            scheduled_at=task.due_date,
        )
    record_audit(
        db,
        current_user,
        "FOLLOW_UP_CREATE",
        "FOLLOW_UP",
        task.id,
        after_data=model_snapshot(
            task,
            (
                "inquiry_id",
                "owner_id",
                "title",
                "priority",
                "status",
                "due_date",
            ),
        ),
    )
    db.commit()
    db.refresh(task)
    return follow_up_out(task)


@app.patch("/api/follow-ups/{task_id}", response_model=FollowUpOut)
def update_follow_up(
    task_id: int,
    payload: FollowUpUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_FOLLOW_UPS_MANAGE_OWN)
    ),
    db: Session = Depends(get_db),
) -> FollowUpOut:
    task = db.get(FollowUpTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Follow-up task not found.")
    require_owned_resource(current_user, task.owner_id)
    before = model_snapshot(
        task,
        ("owner_id", "title", "priority", "status", "due_date", "completed_at"),
    )
    changes = payload.model_dump(exclude_unset=True)
    if "owner_id" in changes:
        requested_owner = changes["owner_id"]
        if current_user.role == "SALES":
            if requested_owner != current_user.id:
                raise HTTPException(
                    status_code=403,
                    detail="SALES users cannot reassign tasks.",
                )
        if requested_owner is not None:
            get_assignable_user(db, requested_owner)
    for field in ("title", "description"):
        if field in changes:
            changes[field] = changes[field].strip()
    if "due_date" in changes:
        changes["due_date"] = naive_utc(changes["due_date"])
    if "status" in changes:
        changes["completed_at"] = (
            utc_now() if changes["status"] == "COMPLETED" else None
        )
    for field, value in changes.items():
        setattr(task, field, value)
    if task.status != "COMPLETED":
        enqueue_task(
            db,
            "FOLLOW_UP_CHECK",
            {"inquiry_id": task.inquiry_id},
            scheduled_at=task.due_date,
        )
    record_audit(
        db,
        current_user,
        "FOLLOW_UP_UPDATE",
        "FOLLOW_UP",
        task.id,
        before_data=before,
        after_data=model_snapshot(
            task,
            (
                "owner_id",
                "title",
                "priority",
                "status",
                "due_date",
                "completed_at",
            ),
        ),
    )
    db.commit()
    db.refresh(task)
    return follow_up_out(task)


@app.delete("/api/follow-ups/{task_id}", status_code=204)
def delete_follow_up(
    task_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_FOLLOW_UPS_MANAGE_OWN)
    ),
    db: Session = Depends(get_db),
) -> None:
    task = db.get(FollowUpTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Follow-up task not found.")
    require_owned_resource(current_user, task.owner_id)
    record_audit(
        db,
        current_user,
        "FOLLOW_UP_DELETE",
        "FOLLOW_UP",
        task.id,
        before_data=model_snapshot(
            task,
            ("inquiry_id", "owner_id", "title", "priority", "status", "due_date"),
        ),
    )
    db.delete(task)
    db.commit()


@app.get("/api/knowledge/documents", response_model=list[KnowledgeDocumentOut])
def list_knowledge_documents(
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> list[KnowledgeDocumentOut]:
    documents = db.scalars(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.is_deleted.is_(False))
        .order_by(
            KnowledgeDocument.updated_at.desc(), KnowledgeDocument.id.desc()
        )
    ).all()
    return [knowledge_document_out(db, item) for item in documents]


@app.patch(
    "/api/knowledge/documents/{document_id}",
    response_model=KnowledgeDocumentOut,
)
def update_knowledge_document(
    document_id: int,
    payload: KnowledgeDocumentUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentOut:
    document = db.get(KnowledgeDocument, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    if payload.is_active and document.processing_status != "PROCESSED":
        raise HTTPException(status_code=422, detail="Only processed knowledge documents can be activated.")
    before = {"is_active": document.is_active}
    document.is_active = payload.is_active
    document.updated_at = utc_now()
    record_audit(
        db,
        current_user,
        "KNOWLEDGE_DOCUMENT_UPDATE",
        "KNOWLEDGE_DOCUMENT",
        document.id,
        before_data=before,
        after_data={"is_active": document.is_active},
    )
    db.commit()
    db.refresh(document)
    return knowledge_document_out(db, document)


@app.post(
    "/api/knowledge/upload",
    response_model=KnowledgeDocumentOut,
    status_code=201,
)
async def upload_knowledge(
    file: UploadFile = File(...),
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentOut:
    filename = Path(file.filename or "").name
    content_bytes = await file.read(MAX_FILE_SIZE + 1)
    inspected, asset = secure_upload(
        db, filename, content_bytes, file.content_type, "KNOWLEDGE", current_user
    )
    suffix = inspected.extension

    document = KnowledgeDocument(
        name=filename,
        file_type=suffix[1:].upper(),
        file_path="",
        content="",
        processing_status="UPLOADED",
        is_active=False,
        uploaded_by=current_user.id,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    try:
        extracted = parse_document(filename, content_bytes)
    except KnowledgeParseError as exc:
        asset.status = "BLOCKED"
        document.processing_status = "FAILED"
        document.is_active = False
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    upload_dir = storage_root() / "knowledge"
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{suffix}"
    destination = upload_dir / stored_name
    try:
        destination.write_bytes(content_bytes)
    except OSError as exc:
        asset.status = "BLOCKED"
        db.commit()
        raise HTTPException(status_code=500, detail="Unable to store knowledge file.") from exc
    document.file_path = stored_file_path(destination)
    document.content = extracted
    document.processing_status = "PROCESSED"
    document.updated_at = utc_now()
    asset.status = "PROCESSED"
    db.add_all([
        KnowledgeChunk(document_id=document.id, **item)
        for item in chunk_text(extracted)
    ])
    db.commit()
    db.refresh(document)
    chunks = list(db.scalars(
        select(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
    ).all())
    embedding_job = enqueue_task(
        db,
        "EMBEDDING_BUILD",
        {"document_id": document.id},
        deduplicate=False,
    )
    db.commit()
    execute_task(db, embedding_job)
    document.is_active = False
    record_audit(
        db,
        current_user,
        "KNOWLEDGE_DOCUMENT_UPLOAD",
        "KNOWLEDGE_DOCUMENT",
        document.id,
        after_data={
            **model_snapshot(
                document,
                (
                    "name",
                    "file_type",
                    "is_active",
                ),
            ),
            "chunk_count": len(chunks),
            "embedding_job_id": embedding_job.id,
            "embedding_status": embedding_job.status,
        },
    )
    db.commit()
    db.refresh(document)
    return knowledge_document_out(db, document)


@app.patch(
    "/api/knowledge/chunks/{chunk_id}",
    response_model=KnowledgeChunkOut,
)
def update_knowledge_chunk(
    chunk_id: int,
    payload: KnowledgeChunkUpdate,
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> KnowledgeChunk:
    chunk = db.get(KnowledgeChunk, chunk_id)
    if not chunk:
        raise HTTPException(status_code=404, detail="Knowledge chunk not found.")
    before = model_snapshot(
        chunk,
        ("content", "category", "keywords", "importance", "is_active"),
    )
    if payload.content is None:
        raise HTTPException(status_code=422, detail="content is required.")
    chunk.content = payload.content.strip()
    chunk.category, chunk.keywords, chunk.importance = classify_chunk(chunk.content)
    db.flush()
    embedding_job = enqueue_task(db, "EMBEDDING_BUILD", {"document_id": chunk.document_id}, deduplicate=False)
    db.commit()
    execute_task(db, embedding_job)
    record_audit(
        db,
        current_user,
        "KNOWLEDGE_CHUNK_UPDATE",
        "KNOWLEDGE_CHUNK",
        chunk.id,
        before_data=before,
        after_data=model_snapshot(
            chunk,
            ("content", "category", "keywords", "importance"),
        ),
    )
    db.commit()
    db.refresh(chunk)
    return chunk


@app.get(
    "/api/knowledge/documents/{document_id}/chunks",
    response_model=list[KnowledgeChunkOut],
)
def list_knowledge_chunks(
    document_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> list[KnowledgeChunk]:
    document = db.get(KnowledgeDocument, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    return list(db.scalars(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document_id)
        .order_by(KnowledgeChunk.chunk_index)
    ).all())


@app.post(
    "/api/knowledge/documents/{document_id}/embeddings/regenerate",
    response_model=KnowledgeDocumentOut,
)
def regenerate_knowledge_embeddings(
    document_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentOut:
    document = db.get(KnowledgeDocument, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    chunks = list(db.scalars(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_id == document_id)
        .order_by(KnowledgeChunk.chunk_index)
    ).all())
    if not chunks:
        raise HTTPException(status_code=422, detail="Document has no knowledge chunks.")
    job = enqueue_task(
        db,
        "EMBEDDING_BUILD",
        {"document_id": document.id},
        deduplicate=False,
    )
    db.commit()
    execute_task(db, job)
    record_audit(
        db,
        current_user,
        "EMBEDDING_REGENERATE",
        "KNOWLEDGE_DOCUMENT",
        document.id,
        after_data={"task_job_id": job.id, "task_status": job.status},
    )
    db.commit()
    db.refresh(document)
    return knowledge_document_out(db, document)


@app.delete("/api/knowledge/documents/{document_id}", status_code=204)
def delete_knowledge_document(
    document_id: int,
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_MANAGE)
    ),
    db: Session = Depends(get_db),
) -> None:
    document = db.get(KnowledgeDocument, document_id)
    if not document or document.is_deleted:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    record_audit(
        db,
        current_user,
        "KNOWLEDGE_DOCUMENT_DELETE",
        "KNOWLEDGE_DOCUMENT",
        document.id,
        before_data=model_snapshot(
            document,
            ("name", "file_type", "file_path", "version", "status", "is_active"),
        ),
        after_data={
            "status": "DISABLED",
            "is_active": False,
            "is_deleted": True,
        },
    )
    document.is_deleted = True
    document.deleted_at = utc_now()
    document.is_active = False
    document.updated_at = utc_now()
    db.commit()


@app.post(
    "/api/knowledge/search",
    response_model=list[KnowledgeSearchResult],
)
def search_knowledge(
    payload: KnowledgeSearchRequest,
    current_user: User = Depends(
        require_permission(PERMISSION_KNOWLEDGE_SEARCH)
    ),
    db: Session = Depends(get_db),
) -> list[KnowledgeSearchResult]:
    results = retrieve_knowledge(
        db,
        payload.query,
        payload.limit,
        payload.category,
        payload.mode,
        current_user.id,
    )
    return [KnowledgeSearchResult(**item) for item in results]


# Application-level feature routes share the existing identity, database and audit stack.
app.include_router(desk_router)
app.include_router(workspace_profile.router)
app.include_router(knowledge_router)
app.include_router(marketing_router)
app.include_router(directory_router)
app.include_router(intake_router)
