from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


UserRole = Literal["ADMIN", "SALES_MANAGER", "SALES"]
UserStatus = Literal["ACTIVE", "DISABLED"]


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    display_name: str = Field(default="", max_length=120)
    email: str = Field(
        min_length=3,
        max_length=180,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = "SALES"
    status: UserStatus = "ACTIVE"


class UserUpdate(BaseModel):
    username: Optional[str] = Field(default=None, min_length=2, max_length=80)
    display_name: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=180,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    role: Optional[UserRole] = None
    status: Optional[UserStatus] = None


class UserSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    email: str
    role: UserRole
    status: UserStatus = "ACTIVE"


class UserOut(UserSummaryOut):
    status: UserStatus
    created_at: datetime
    updated_at: datetime
    last_login_at: Optional[datetime] = None
    assigned_inquiries: int = 0
    assigned_tasks: int = 0
    sla_overdue: int = 0


class AuthStatusOut(BaseModel):
    workspace_name: str = ""
    workspace_locked: bool = False
    setup_protected: bool = False
    auth_enabled: bool = True
    bootstrap_required: bool
    initialized: bool
    authenticated: bool = False
    user: Optional[UserSummaryOut] = None


class BootstrapAdminRequest(BaseModel):
    workspace_name: str = Field(default="", max_length=60)
    setup_code: str = Field(default="", max_length=128, repr=False)
    username: str = Field(min_length=2, max_length=80)
    display_name: str = Field(default="Administrator", max_length=120)
    email: str = Field(
        min_length=3,
        max_length=180,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(ge=1)
    user: UserOut


class MeOut(UserOut):
    permissions: list[str] = Field(default_factory=list)


class TaskStatusSummary(BaseModel):
    pending: int = 0
    running: int = 0
    success: int = 0
    failed: int = 0


class TeamRankingItem(BaseModel):
    user_id: int
    username: str
    display_name: str
    assigned_inquiries: int = 0
    pending_tasks: int = 0
    drafted_replies: int = 0
    closed_inquiries: int = 0
    average_response_hours: Optional[float] = None


class DashboardStats(BaseModel):
    inquiry_count: int = 0
    customer_count: int = 0
    follow_up_count: int = 0
    won_count: int = 0


class SalesPipelineCreate(BaseModel):
    stage: str = Field(default="NEW", pattern="^(NEW|FOLLOWING|WON|LOST)$")
    change_reason: str = Field(default="", max_length=2000)


class SalesPipelineUpdate(BaseModel):
    stage: str = Field(pattern="^(NEW|FOLLOWING|WON|LOST)$")
    change_reason: str = Field(default="", max_length=2000)


class SalesPipelineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_id: int
    inquiry_id: int
    stage: str
    created_at: datetime
    updated_at: datetime


class PipelineStageHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    pipeline_id: int
    old_stage: str
    new_stage: str
    changed_by: Optional[int]
    change_reason: str
    changed_at: datetime
    created_at: datetime


class CustomerOut(BaseModel):
    id: int
    company_name: str
    contact_name: str
    email: str
    country: str
    status: str
    last_contact_at: str


class CustomerUpdate(BaseModel):
    company_name: Optional[str] = Field(
        default=None, min_length=1, max_length=150
    )
    contact_name: Optional[str] = Field(
        default=None, min_length=1, max_length=100
    )
    email: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=180,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )
    country: Optional[str] = Field(default=None, min_length=1, max_length=80)
    status: Optional[str] = Field(default=None, min_length=1, max_length=30)


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: Optional[int]
    user: Optional[UserSummaryOut] = None
    action: str
    resource_type: str
    resource_id: str
    old_value: dict[str, Any] = Field(default_factory=dict)
    new_value: dict[str, Any] = Field(default_factory=dict)
    ip_address: str = ""
    created_at: datetime


class AIUsageMetric(BaseModel):
    key: str
    label: str
    calls: int
    request_tokens: int
    response_tokens: int
    total_tokens: int
    estimated_cost: float
    success_count: int
    failed_count: int
    success_rate: float


class AIUsageSummary(BaseModel):
    today: AIUsageMetric
    month: AIUsageMetric
    by_model: list[AIUsageMetric] = Field(default_factory=list)
    by_task: list[AIUsageMetric] = Field(default_factory=list)
    by_user: list[AIUsageMetric] = Field(default_factory=list)


class AIModelConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    model_name: str
    task_type: str
    enabled: bool
    max_tokens: int
    temperature: float
    created_at: datetime


TaskType = Literal[
    "EMAIL_SYNC",
    "AI_ANALYSIS",
    "EMBEDDING_BUILD",
    "FOLLOW_UP_CHECK",
]
TaskJobStatus = Literal["PENDING", "RUNNING", "SUCCESS", "FAILED"]


class TaskJobCreate(BaseModel):
    task_type: TaskType
    payload: dict[str, Any] = Field(default_factory=dict)
    scheduled_at: Optional[datetime] = None


class TaskJobRetryRequest(BaseModel):
    scheduled_at: Optional[datetime] = None
    run_immediately: bool = True


class TaskJobOut(BaseModel):
    id: int
    task_type: TaskType
    status: TaskJobStatus
    payload: dict[str, Any] = Field(default_factory=dict)
    retry_count: int
    error_message: str
    scheduled_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    result: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AnalysisOut(BaseModel):
    customer_intent: str
    urgency: str
    key_requirements: list[str]
    suggested_reply: str
    confidence: float


class InquiryAnalysisRequest(BaseModel):
    inquiry_text: str


class InquiryAIAnalysisOut(BaseModel):
    customer_country: str
    product: str
    quantity: str
    material: str
    requirements: str
    urgency: str
    suggested_reply: str


class ProductBase(BaseModel):
    product_name: str = Field(min_length=1, max_length=180)
    model_number: str = Field(min_length=1, max_length=100)
    category: str = Field(default="", max_length=100)
    material: str = Field(default="", max_length=120)
    size: str = Field(default="", max_length=120)
    surface_finish: str = Field(default="", max_length=120)
    moq: str = Field(default="", max_length=80)
    packaging: str = Field(default="", max_length=255)
    oem_odm: str = ""
    description: str = ""
    keywords: str = ""
    image_url: str = Field(default="", max_length=500)


class ProductCreate(ProductBase):
    pass


class ProductUpdate(ProductBase):
    pass


class ProductOut(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
    source: str = "manual"
    external_id: Optional[str] = None
    last_synced_at: Optional[datetime] = None


class ProductKnowledgeProfileUpdate(BaseModel):
    summary: Optional[str] = Field(default=None, max_length=10000)
    selling_points: Optional[list[str]] = None
    applications: Optional[list[str]] = None
    target_markets: Optional[list[str]] = None
    customer_types: Optional[list[str]] = None
    sales_notes: Optional[str] = Field(default=None, max_length=10000)


class ProductKnowledgeProfileOut(BaseModel):
    id: int
    product_id: Optional[int]
    summary: str
    selling_points: list[str]
    applications: list[str]
    target_markets: list[str]
    customer_types: list[str]
    sales_notes: str
    faq_count: int
    completeness_score: float
    source_references: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class ProductCompletenessOut(BaseModel):
    product_id: int
    product_name: str
    model_number: str
    score: float
    missing_fields: list[str]
    faq_count: int
    has_product_knowledge: bool


class ProductFAQCreate(BaseModel):
    question: str = Field(min_length=1, max_length=5000)
    answer: str = Field(min_length=1, max_length=20000)
    category: Literal["PRODUCT", "OEM", "QUALITY", "SHIPPING", "PAYMENT", "GENERAL"] = "GENERAL"
    source_type: Literal["MANUAL", "KNOWLEDGE_BASE", "MOCK_AI"] = "MANUAL"


class ProductFAQUpdate(BaseModel):
    question: Optional[str] = Field(default=None, min_length=1, max_length=5000)
    answer: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    category: Optional[Literal["PRODUCT", "OEM", "QUALITY", "SHIPPING", "PAYMENT", "GENERAL"]] = None


class ProductFAQOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: Optional[int]
    question: str
    answer: str
    category: str
    source_type: str
    created_at: datetime
    updated_at: datetime


class ProductMarketingGenerateRequest(BaseModel):
    content_type: Literal["DESCRIPTION", "SELLING_POINTS", "EMAIL", "WHATSAPP", "SEO", "BROCHURE"]
    language: str = Field(default="en", pattern="^[a-z]{2,3}(?:-[A-Za-z]{2,4})?$", max_length=12)
    include_rag: bool = False


class ProductMarketingUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=500)
    content: Optional[str] = Field(default=None, min_length=1, max_length=50000)


class ProductMarketingContentOut(BaseModel):
    id: int
    product_id: Optional[int]
    content_type: str
    language: str
    title: str
    content: str
    source: str
    source_references: list[dict[str, Any]]
    version: int
    status: str
    safety_warnings: list[str]
    created_by: Optional[int]
    updated_by: Optional[int]
    created_at: datetime
    updated_at: datetime


class ProductMatchRequest(BaseModel):
    requirement_text: str = Field(min_length=1)
    limit: int = Field(default=5, ge=1, le=20)
    inquiry_id: Optional[int] = None


class ProductMatchOut(BaseModel):
    product_id: int
    model_number: str
    product_name: str
    match_reason: str
    match_score: int


class ProductSalesMetricOut(BaseModel):
    product_id: int
    product_name: str
    model_number: str
    category: str
    match_count: int
    inquiry_count: int
    reply_count: int
    won_count: int
    lost_count: int
    conversion_rate: float


class CountryProductItemOut(BaseModel):
    product_id: int
    product_name: str
    model_number: str
    inquiry_count: int


class CountryProductsOut(BaseModel):
    country: str
    products: list[CountryProductItemOut]


class ProductRecommendationRequest(BaseModel):
    inquiry_id: int = Field(ge=1)


class ProductRecommendationOut(BaseModel):
    product_id: int
    product_name: str
    model_number: str
    score: float
    reasons: list[str]


class MatchedProductInput(BaseModel):
    product_id: Optional[int] = None
    model_number: str = ""
    product_name: str = ""
    category: str = ""
    material: str = ""
    description: str = ""
    moq: str = ""
    oem_odm: str = ""
    match_reason: str = ""
    match_score: float = 0


class ReplyGenerateRequest(BaseModel):
    inquiry_id: Optional[int] = None
    inquiry_text: str = Field(min_length=1)
    matched_products: list[MatchedProductInput] = Field(default_factory=list)
    reply_type: Literal[
        "initial",
        "follow_up",
        "product_introduction",
        "requirement_confirmation",
    ] = "initial"
    language: str = Field(default="English", min_length=1, max_length=50)
    tone: str = Field(default="professional", min_length=1, max_length=50)


class KnowledgeCitation(BaseModel):
    document_name: str
    chunk_id: int
    content: str
    category: str
    importance: str
    provenance: Optional[dict[str, Any]] = None


class ProductKnowledgeCitation(BaseModel):
    product_id: int
    knowledge_field: str
    source: str
    summary: str


class ReplyGenerateOut(BaseModel):
    subject: str
    body: str
    follow_up_question: list[str]
    reply_id: Optional[int] = None
    version: Optional[int] = None
    knowledge_sources: list[KnowledgeCitation] = Field(default_factory=list)
    product_knowledge_sources: list[ProductKnowledgeCitation] = Field(default_factory=list)


InquiryStatus = Literal[
    "NEW",
    "ANALYZED",
    "PRODUCT_MATCHED",
    "REPLY_DRAFTED",
    "REPLIED",
    "FOLLOW_UP",
    "CLOSED",
]
SLAStatus = Literal["PENDING", "OVERDUE", "MET"]


class InquiryCreate(BaseModel):
    customer_id: Optional[int] = None
    content: str = Field(min_length=1)
    source: str = Field(default="manual", max_length=50)


class InquiryStatusUpdate(BaseModel):
    status: InquiryStatus


class InquiryOwnerUpdate(BaseModel):
    owner_id: Optional[int] = Field(default=None, ge=1)


class InquiryCustomerOut(BaseModel):
    id: Optional[int] = None
    company_name: str = ""
    contact_name: str = ""
    email: str = ""
    country: str = ""


class InquiryListOut(BaseModel):
    id: int
    customer: InquiryCustomerOut
    content: str
    product_requirement: str
    status: InquiryStatus
    source: str
    created_at: datetime
    owner_id: Optional[int] = None
    owner: Optional[UserSummaryOut] = None
    first_response_at: Optional[datetime] = None
    sla_deadline: Optional[datetime] = None
    sla_status: SLAStatus = "PENDING"


class ReplyHistoryCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)
    reply_type: str = Field(default="initial", max_length=50)
    created_by: str = Field(default="Sales User", max_length=100)
    knowledge_sources: list[KnowledgeCitation] = Field(default_factory=list)


class ReplyHistoryOut(BaseModel):
    id: int
    inquiry_id: int
    subject: str
    body: str
    reply_type: str
    version: int
    created_at: datetime
    created_by: str
    knowledge_sources: list[KnowledgeCitation] = Field(default_factory=list)
    product_knowledge_sources: list[ProductKnowledgeCitation] = Field(default_factory=list)
    status: Literal["DRAFT", "REVIEWING", "APPROVED", "SENT", "FAILED"] = "DRAFT"
    reviewed_at: Optional[datetime] = None
    reviewed_by: str = ""
    review_note: str = ""
    risk_level: Literal["LOW", "MEDIUM", "HIGH"] = "LOW"
    risk_warnings: list[str] = Field(default_factory=list)


class InquiryDetailOut(InquiryListOut):
    analysis_result: dict
    matched_products: list[dict]
    replies: list[ReplyHistoryOut]


FollowUpStatus = Literal["PENDING", "COMPLETED", "OVERDUE"]
FollowUpPriority = Literal["HIGH", "MEDIUM", "LOW"]


class FollowUpCreate(BaseModel):
    inquiry_id: int
    title: str = Field(min_length=1, max_length=180)
    description: str = ""
    priority: FollowUpPriority = "MEDIUM"
    status: FollowUpStatus = "PENDING"
    due_date: datetime
    owner_id: Optional[int] = Field(default=None, ge=1)


class FollowUpUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=180)
    description: Optional[str] = None
    priority: Optional[FollowUpPriority] = None
    status: Optional[FollowUpStatus] = None
    due_date: Optional[datetime] = None
    owner_id: Optional[int] = Field(default=None, ge=1)


class FollowUpOut(BaseModel):
    id: int
    inquiry_id: int
    customer: InquiryCustomerOut
    inquiry_content: str
    title: str
    description: str
    priority: FollowUpPriority
    status: FollowUpStatus
    due_date: datetime
    created_at: datetime
    completed_at: Optional[datetime]
    owner_id: Optional[int] = None
    owner: Optional[UserSummaryOut] = None


class MyWorkSummary(BaseModel):
    my_inquiries: int = 0
    pending_follow_ups: int = 0
    overdue_follow_ups: int = 0
    sla_overdue: int = 0


class MyWorkOut(BaseModel):
    owner: UserSummaryOut
    summary: MyWorkSummary = Field(default_factory=MyWorkSummary)
    inquiries: list[InquiryListOut] = Field(default_factory=list)
    follow_up_tasks: list[FollowUpOut] = Field(default_factory=list)


class KnowledgeDocumentOut(BaseModel):
    id: int
    name: str
    file_type: str
    file_path: str
    processing_status: Literal["UPLOADED", "PROCESSED", "FAILED"]
    is_active: bool
    content_preview: str
    chunks_count: int
    categories: list[str]
    importance: Literal["HIGH", "MEDIUM", "LOW"]
    embedding_status: Literal["READY", "FAILED", "MISSING"]
    embedding_model: str
    uploaded_by: Optional[UserSummaryOut] = None
    created_at: datetime
    updated_at: datetime


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=20)
    category: Optional[Literal[
        "company", "product", "oem", "quality", "shipping", "payment", "faq"
    ]] = None
    mode: Literal["keyword", "vector", "hybrid"] = "hybrid"


class KnowledgeSearchResult(BaseModel):
    chunk_id: int
    document_id: int
    document_name: str
    file_type: str
    content: str
    category: str
    importance: str
    keywords: str
    score: float
    keyword_score: float
    vector_score: float
    importance_score: float
    mode: Literal["keyword", "vector", "hybrid"]
    provenance: Optional[dict[str, Any]] = None


class KnowledgeChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    content: str
    chunk_index: int
    category: str
    keywords: str
    importance: str
    is_active: bool
    created_at: datetime


class KnowledgeDocumentUpdate(BaseModel):
    is_active: bool


class KnowledgeChunkUpdate(BaseModel):
    content: Optional[str] = Field(default=None, min_length=1)


ReplyApprovalStatus = Literal["DRAFT", "REVIEWING", "APPROVED", "SENT", "FAILED"]
ReplyRiskLevel = Literal["LOW", "MEDIUM", "HIGH"]


class PendingReplyOut(ReplyHistoryOut):
    conversation_id: Optional[int] = None
    customer: Optional[InquiryCustomerOut] = None
    inquiry_content: str = ""
    warnings: list[str] = Field(default_factory=list)


class ReplyReviewRequest(BaseModel):
    status: ReplyApprovalStatus
    reviewed_by: str = Field(default="Sales Reviewer", min_length=1, max_length=100)
    review_note: str = Field(default="", max_length=2000)


class ReplyReviewOut(ReplyHistoryOut):
    conversation_id: Optional[int] = None
    warnings: list[str] = Field(default_factory=list)


class ReplyValidationRequest(BaseModel):
    subject: str = Field(default="", max_length=255)
    body: str = Field(min_length=1, max_length=50000)
    knowledge_sources: list[KnowledgeCitation] = Field(default_factory=list)


class ReplyValidationOut(BaseModel):
    risk_level: ReplyRiskLevel
    warnings: list[str] = Field(default_factory=list)
