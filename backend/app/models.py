from .time_utils import utc_now
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_status_role", "status", "role"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(
        String(80), unique=True, nullable=False, index=True
    )
    display_name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str] = mapped_column(
        String(180), unique=True, nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(
        String(30), default="SALES", server_default="SALES", index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="ACTIVE", server_default="ACTIVE", index=True
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), default="", server_default=""
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    token_version: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now
    )
    assigned_inquiries: Mapped[list["Inquiry"]] = relationship(
        back_populates="owner"
    )
    assigned_tasks: Mapped[list["FollowUpTask"]] = relationship(
        back_populates="owner"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="user")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
        Index("ix_audit_logs_action_created", "action", "created_at"),
        Index(
            "ix_audit_logs_resource",
            "resource_type",
            "resource_id",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(100), index=True)
    resource_type: Mapped[str] = mapped_column(String(80), index=True)
    resource_id: Mapped[str] = mapped_column(String(100), default="", index=True)
    before_data: Mapped[str] = mapped_column(
        Text, default="{}", server_default="{}"
    )
    after_data: Mapped[str] = mapped_column(
        Text, default="{}", server_default="{}"
    )
    old_value: Mapped[str] = mapped_column(
        Text, default="{}", server_default="{}"
    )
    new_value: Mapped[str] = mapped_column(
        Text, default="{}", server_default="{}"
    )
    ip_address: Mapped[str] = mapped_column(
        String(45), default="", server_default=""
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, index=True
    )
    user: Mapped[Optional[User]] = relationship(back_populates="audit_logs")


class TaskJob(Base):
    __tablename__ = "task_jobs"
    __table_args__ = (
        Index("ix_task_jobs_status_scheduled", "status", "scheduled_at"),
        Index("ix_task_jobs_type_status", "task_type", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    task_type: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(
        String(20), default="PENDING", server_default="PENDING", index=True
    )
    payload: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    retry_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    error_message: Mapped[str] = mapped_column(
        Text, default="", server_default=""
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, index=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    result: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, index=True
    )


class BackgroundJob(Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        Index("ix_background_jobs_status_scheduled", "status", "scheduled_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(
        String(20), default="PENDING", server_default="PENDING", index=True
    )
    payload: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_retry: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, index=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    error_message: Mapped[str] = mapped_column(Text, default="", server_default="")
    result: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        Index("ix_ai_usage_logs_user_created", "user_id", "created_at"),
        Index("ix_ai_usage_logs_task_created", "task_type", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(String(40), index=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    task_type: Mapped[str] = mapped_column(String(40), index=True)
    request_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    response_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    total_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    estimated_cost: Mapped[float] = mapped_column(
        Numeric(12, 8), default=0, server_default="0"
    )
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), index=True)
    error_message: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class AIModelConfig(Base):
    __tablename__ = "ai_model_configs"
    __table_args__ = (
        UniqueConstraint("provider", "model_name", "task_type", name="uq_ai_model_config"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(40), index=True)
    model_name: Mapped[str] = mapped_column(String(120), index=True)
    task_type: Mapped[str] = mapped_column(String(40), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1", index=True)
    max_tokens: Mapped[int] = mapped_column(Integer, default=2048, server_default="2048")
    temperature: Mapped[float] = mapped_column(Float, default=0.2, server_default="0.2")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(150))
    contact_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    country: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(30), default="跟进中")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    inquiries: Mapped[list["Inquiry"]] = relationship(back_populates="customer")


class SalesPipeline(Base):
    __tablename__ = "sales_pipeline"
    __table_args__ = (
        UniqueConstraint("inquiry_id", name="uq_sales_pipeline_inquiry"),
        Index("ix_sales_pipeline_stage_updated", "stage", "updated_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), index=True
    )
    inquiry_id: Mapped[int] = mapped_column(
        ForeignKey("inquiries.id", ondelete="CASCADE"), index=True
    )
    stage: Mapped[str] = mapped_column(String(20), default="NEW", server_default="NEW", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now
    )


class PipelineStageHistory(Base):
    __tablename__ = "pipeline_stage_history"
    __table_args__ = (Index("ix_pipeline_history_pipeline_changed", "pipeline_id", "changed_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    pipeline_id: Mapped[int] = mapped_column(
        ForeignKey("sales_pipeline.id", ondelete="CASCADE"), index=True
    )
    old_stage: Mapped[str] = mapped_column(String(20), default="")
    new_stage: Mapped[str] = mapped_column(String(20), index=True)
    changed_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    change_reason: Mapped[str] = mapped_column(Text, default="")
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class Inquiry(Base):
    __tablename__ = "inquiries"
    __table_args__ = (
        Index("ix_inquiries_source_status_created", "source", "status", "created_at"),
        Index(
            "ix_inquiries_owner_status_sla",
            "owner_id",
            "status",
            "sla_deadline",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"))
    owner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(50), default="manual")
    source_reference: Mapped[str] = mapped_column(
        String(255), default="", server_default="", index=True
    )
    status: Mapped[str] = mapped_column(
        String(30), default="NEW", server_default="NEW", index=True
    )
    analysis_result: Mapped[Optional[str]] = mapped_column(Text)
    matched_products: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    first_response_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)
    sla_deadline: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        default=lambda: utc_now() + timedelta(hours=24),
        index=True,
    )
    customer: Mapped[Optional[Customer]] = relationship(back_populates="inquiries")
    owner: Mapped[Optional[User]] = relationship(
        back_populates="assigned_inquiries"
    )
    replies: Mapped[list["ReplyHistory"]] = relationship(
        back_populates="inquiry", cascade="all, delete-orphan"
    )
    follow_up_tasks: Mapped[list["FollowUpTask"]] = relationship(
        back_populates="inquiry", cascade="all, delete-orphan"
    )


class ReplyHistory(Base):
    __tablename__ = "reply_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    inquiry_id: Mapped[int] = mapped_column(
        ForeignKey("inquiries.id"), nullable=False, index=True
    )
    subject: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    reply_type: Mapped[str] = mapped_column(String(50), default="initial")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    created_by: Mapped[str] = mapped_column(String(100), default="AI Assistant")
    knowledge_sources: Mapped[str] = mapped_column(Text, default="[]")
    product_knowledge_sources: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    status: Mapped[str] = mapped_column(
        String(20), default="DRAFT", server_default="DRAFT", index=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    reviewed_by: Mapped[str] = mapped_column(String(100), default="")
    review_note: Mapped[str] = mapped_column(Text, default="")
    risk_level: Mapped[str] = mapped_column(
        String(20), default="LOW", server_default="LOW", index=True
    )
    risk_warnings: Mapped[str] = mapped_column(Text, default="[]")
    inquiry: Mapped[Inquiry] = relationship(back_populates="replies")


class FollowUpTask(Base):
    __tablename__ = "follow_up_tasks"
    __table_args__ = (
        Index("ix_follow_up_tasks_status_due_date", "status", "due_date"),
        Index("ix_follow_up_tasks_priority_due_date", "priority", "due_date"),
        Index(
            "ix_follow_up_tasks_owner_status_due",
            "owner_id",
            "status",
            "due_date",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    inquiry_id: Mapped[int] = mapped_column(
        ForeignKey("inquiries.id"), nullable=False, index=True
    )
    owner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(
        String(20), default="MEDIUM", server_default="MEDIUM", index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="PENDING", server_default="PENDING", index=True
    )
    due_date: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    inquiry: Mapped[Inquiry] = relationship(back_populates="follow_up_tasks")
    owner: Mapped[Optional[User]] = relationship(back_populates="assigned_tasks")


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default="")
    unit_price_cents: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(10), default="USD")
    product_name: Mapped[str] = mapped_column(String(180), default="")
    model_number: Mapped[str] = mapped_column(String(100), default="", index=True)
    category: Mapped[str] = mapped_column(String(100), default="")
    material: Mapped[str] = mapped_column(String(120), default="")
    size: Mapped[str] = mapped_column(String(120), default="")
    surface_finish: Mapped[str] = mapped_column(String(120), default="")
    moq: Mapped[str] = mapped_column(String(80), default="")
    packaging: Mapped[str] = mapped_column(String(255), default="")
    oem_odm: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[str] = mapped_column(Text, default="")
    image_url: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(
        String(30), default="manual", server_default="manual", index=True
    )
    external_id: Mapped[Optional[str]] = mapped_column(
        String(120), unique=True, nullable=True, index=True
    )
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now
    )


class ProductSalesMetric(Base):
    __tablename__ = "product_sales_metrics"
    __table_args__ = (
        Index("ix_product_sales_metrics_product_calculated", "product_id", "last_calculated_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    match_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    inquiry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reply_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    won_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    lost_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    conversion_rate: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    last_calculated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class ProductKnowledgeProfile(Base):
    __tablename__ = "product_knowledge_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, unique=True, index=True
    )
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    selling_points: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    applications: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    target_markets: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    customer_types: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    sales_notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    faq_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completeness_score: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    source_references: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class ProductFAQ(Base):
    __tablename__ = "product_faqs"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), default="GENERAL", index=True)
    source_type: Mapped[str] = mapped_column(String(30), default="MANUAL", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class ProductKnowledgeAudit(Base):
    __tablename__ = "product_knowledge_audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(40), index=True)
    old_value: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    new_value: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    operator_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class ProductMarketingContent(Base):
    __tablename__ = "product_marketing_contents"
    __table_args__ = (
        UniqueConstraint("product_id", "content_type", "language", "version", name="uq_product_marketing_version"),
        Index("ix_product_marketing_product_type_language", "product_id", "content_type", "language"),
        Index("ix_product_marketing_status_updated", "status", "updated_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True
    )
    content_type: Mapped[str] = mapped_column(String(30), index=True)
    language: Mapped[str] = mapped_column(String(12), default="en", index=True)
    title: Mapped[str] = mapped_column(String(500), default="", server_default="")
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(30), default="MOCK_AI", index=True)
    source_references: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", server_default="DRAFT", index=True)
    safety_warnings: Mapped[str] = mapped_column(Text, default="[]", server_default="[]")
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    updated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class FileAsset(Base):
    __tablename__ = "file_assets"
    __table_args__ = (
        Index("ix_file_assets_hash_status", "file_hash", "status"),
        Index("ix_file_assets_source_created", "source", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), index=True)
    file_hash: Mapped[str] = mapped_column(String(64), index=True)
    file_type: Mapped[str] = mapped_column(String(20), index=True)
    size: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(40), index=True)
    uploaded_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="UPLOADED", server_default="UPLOADED", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    file_type: Mapped[str] = mapped_column(String(20), index=True)
    file_path: Mapped[str] = mapped_column(String(500), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    processing_status: Mapped[str] = mapped_column(
        String(20), default="UPLOADED", server_default="UPLOADED", index=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="1", index=True
    )
    uploaded_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", index=True
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now
    )
    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        Index("ix_knowledge_chunks_document_chunk", "document_id", "chunk_index"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id"), nullable=False, index=True
    )
    content: Mapped[str] = mapped_column(Text)
    chunk_index: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(
        String(30), default="faq", server_default="faq", index=True
    )
    keywords: Mapped[str] = mapped_column(Text, default="")
    importance: Mapped[str] = mapped_column(
        String(20), default="LOW", server_default="LOW", index=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="1", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")
    embedding_record: Mapped[Optional["KnowledgeEmbedding"]] = relationship(
        back_populates="chunk", cascade="all, delete-orphan", uselist=False
    )


class KnowledgeEmbedding(Base):
    __tablename__ = "knowledge_embeddings"
    id: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_chunks.id"), nullable=False, unique=True, index=True
    )
    embedding: Mapped[str] = mapped_column(Text, default="[]")
    model: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(
        String(20), default="READY", server_default="READY", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utc_now, onupdate=utc_now
    )
    chunk: Mapped[KnowledgeChunk] = relationship(back_populates="embedding_record")
