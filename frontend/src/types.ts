export interface DashboardStats {
  inquiry_count: number
  customer_count: number
  follow_up_count: number
  won_count: number
}

export interface ProductSalesMetric {
  product_id: number
  product_name: string
  model_number: string
  category: string
  match_count: number
  inquiry_count: number
  reply_count: number
  won_count: number
  lost_count: number
  conversion_rate: number
}

export interface CountryProducts {
  country: string
  products: Array<{
    product_id: number
    product_name: string
    model_number: string
    inquiry_count: number
  }>
}

export interface ProductRecommendation {
  product_id: number
  product_name: string
  model_number: string
  score: number
  reasons: string[]
}

export type UserRole = 'ADMIN' | 'SALES_MANAGER' | 'SALES'
export type UserStatus = 'ACTIVE' | 'DISABLED'

export interface UserSummary {
  id: number
  username: string
  display_name: string
  email: string
  role: UserRole
  status: UserStatus
}

export interface User extends UserSummary {
  created_at: string
  updated_at: string
  last_login_at?: string | null
  assigned_inquiries: number
  assigned_tasks: number
  sla_overdue: number
}

export interface AuthUser extends UserSummary {
  created_at?: string
  updated_at?: string
  last_login_at?: string | null
  permissions?: string[]
}

export interface AuthStatus {
  workspace_name: string
  workspace_locked: boolean
  setup_protected: boolean
  initialized: boolean
  bootstrap_required: boolean
  auth_enabled: boolean
  authenticated: boolean
  user?: UserSummary | null
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: AuthUser
}

export interface AIUsageMetric {
  key: string
  label: string
  calls: number
  request_tokens: number
  response_tokens: number
  total_tokens: number
  estimated_cost: number
  success_count: number
  failed_count: number
  success_rate: number
}

export interface AIUsageSummary {
  today: AIUsageMetric
  month: AIUsageMetric
  by_model: AIUsageMetric[]
  by_task: AIUsageMetric[]
  by_user: AIUsageMetric[]
}

export interface AIModelConfig {
  id: number
  provider: string
  model_name: string
  task_type: string
  enabled: boolean
  max_tokens: number
  temperature: number
  created_at: string
}

export interface TeamRankingItem {
  user_id: number
  username?: string
  display_name: string
  inquiries?: number
  replies?: number
  completed_tasks?: number
  assigned_inquiries?: number
  pending_tasks?: number
  drafted_replies?: number
  closed_inquiries?: number
  average_response_hours?: number | null
}

export type TaskJobStatus = 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED'

export interface AuditLog {
  id: number
  user_id?: number | null
  user?: UserSummary | null
  action: string
  resource_type: string
  resource_id?: string | number | null
  before_data?: unknown
  after_data?: unknown
  created_at: string
}

export interface Customer {
  id: number
  company_name: string
  contact_name: string
  email: string
  country: string
  status: string
  last_contact_at: string
}

export interface AnalysisResult {
  customer_intent: string
  urgency: string
  key_requirements: string[]
  suggested_reply: string
  confidence: number
}

export interface StructuredAnalysisResult {
  customer_country: string
  product: string
  quantity: string
  material: string
  requirements: string
  urgency: string
  suggested_reply: string
}

export interface Product {
  id: number
  product_name: string
  model_number: string
  category: string
  material: string
  size: string
  surface_finish: string
  moq: string
  packaging: string
  oem_odm: string
  description: string
  keywords: string
  image_url: string
  created_at: string
  updated_at: string
  source: 'manual' | 'website' | string
  external_id?: string | null
  last_synced_at?: string | null
}

export type ProductInput = Omit<Product, 'id' | 'created_at' | 'updated_at' | 'source' | 'external_id' | 'last_synced_at'>

export interface WebsiteProductSyncResult {
  found: number
  imported: number
  skipped: number
  failed: number
}

export interface ProductSyncLog {
  id: number
  source: string
  total_found: number
  imported: number
  skipped: number
  failed: number
  error_summary: string
  created_at: string
}

export interface ProductImportResult {
  imported: number
  skipped: number
  errors: Array<{ row: number; reason: string }>
}

export interface ProductMatch {
  product_id: number
  model_number: string
  product_name: string
  match_reason: string
  match_score: number
}

export type ReplyType =
  | 'initial'
  | 'follow_up'
  | 'product_introduction'
  | 'requirement_confirmation'

export interface ReplyResult {
  subject: string
  body: string
  follow_up_question: string[]
  reply_id?: number | null
  version?: number | null
  knowledge_sources: KnowledgeCitation[]
  product_knowledge_sources: ProductKnowledgeCitation[]
}

export interface ProductKnowledgeCitation {
  product_id: number
  knowledge_field: string
  source: string
  summary: string
}

export type InquiryStatus =
  | 'NEW'
  | 'ANALYZED'
  | 'PRODUCT_MATCHED'
  | 'REPLY_DRAFTED'
  | 'REPLIED'
  | 'FOLLOW_UP'
  | 'CLOSED'

export type SlaStatus = 'PENDING' | 'OVERDUE' | 'MET'

export interface InquiryCustomer {
  id?: number | null
  company_name: string
  contact_name: string
  email: string
  country: string
}

export interface InquiryListItem {
  id: number
  customer: InquiryCustomer
  content: string
  product_requirement: string
  status: InquiryStatus
  source: string
  owner_id: number | null
  owner: UserSummary | null
  first_response_at?: string | null
  sla_deadline?: string | null
  sla_status: SlaStatus
  created_at: string
}

export interface ReplyHistory {
  id: number
  inquiry_id: number
  subject: string
  body: string
  reply_type: string
  version: number
  status: ReplyStatus
  created_at: string
  created_by: string
  knowledge_sources: KnowledgeCitation[]
  product_knowledge_sources: ProductKnowledgeCitation[]
}

export interface ProductCompleteness {
  product_id: number
  product_name: string
  model_number: string
  score: number
  missing_fields: string[]
  faq_count: number
  has_product_knowledge: boolean
}

export interface ProductKnowledgeProfile {
  id: number
  product_id: number | null
  summary: string
  selling_points: string[]
  applications: string[]
  target_markets: string[]
  customer_types: string[]
  sales_notes: string
  faq_count: number
  completeness_score: number
  source_references: Array<Record<string, unknown>>
  created_at: string
  updated_at: string
}
export interface ProductFAQ {
  id: number
  product_id: number | null
  question: string
  answer: string
  category: string
  source_type: string
  created_at: string
  updated_at: string
}

export interface ProductMarketingContent {
  id: number
  product_id: number | null
  content_type: 'DESCRIPTION'|'SELLING_POINTS'|'EMAIL'|'WHATSAPP'|'SEO'|'BROCHURE'
  language: string
  title: string
  content: string
  source: string
  source_references: Array<Record<string, unknown>>
  version: number
  status: 'DRAFT'
  safety_warnings: string[]
  created_by: number | null
  updated_by: number | null
  created_at: string
  updated_at: string
}


export interface InquiryDetail extends InquiryListItem {
  analysis_result: Record<string, unknown>
  matched_products: ProductMatch[]
  replies: ReplyHistory[]
}

export type FollowUpStatus = 'PENDING' | 'COMPLETED' | 'OVERDUE'
export type FollowUpPriority = 'HIGH' | 'MEDIUM' | 'LOW'

export interface FollowUpTask {
  id: number
  inquiry_id: number
  customer: InquiryCustomer
  inquiry_content: string
  owner_id: number | null
  owner: UserSummary | null
  title: string
  description: string
  priority: FollowUpPriority
  status: FollowUpStatus
  due_date: string
  created_at: string
  completed_at?: string | null
}

export type KnowledgeProcessingStatus = 'UPLOADED' | 'PROCESSED' | 'FAILED'

export interface KnowledgeDocument {
  id: number
  name: string
  file_type: string
  file_path: string
  processing_status: KnowledgeProcessingStatus
  is_active: boolean
  content_preview: string
  chunks_count: number
  categories: string[]
  importance: KnowledgeImportance
  embedding_status: 'READY' | 'FAILED' | 'MISSING'
  embedding_model: string
  created_at: string
  updated_at: string
}

export interface KnowledgeSearchResult {
  chunk_id: number
  document_id: number
  document_name: string
  file_type: string
  content: string
  category: string
  importance: KnowledgeImportance
  keywords: string
  score: number
  keyword_score: number
  vector_score: number
  importance_score: number
  mode: RetrievalMode
}

export type RetrievalMode = 'keyword' | 'vector' | 'hybrid'

export type KnowledgeImportance = 'HIGH' | 'MEDIUM' | 'LOW'

export interface KnowledgeChunk {
  id: number
  document_id: number
  content: string
  chunk_index: number
  category: string
  keywords: string
  importance: KnowledgeImportance
  is_active: boolean
  created_at: string
}

export interface KnowledgeCitation {
  document_name: string
  chunk_id: number
  content: string
  category: string
  importance: KnowledgeImportance
}


export type ReplyStatus = 'DRAFT' | 'REVIEWING' | 'APPROVED' | 'SENT' | 'FAILED'
export type ReplyReviewStatus = Extract<ReplyStatus, 'DRAFT' | 'REVIEWING' | 'APPROVED'>
export type ReplyRiskLevel = 'LOW' | 'MEDIUM' | 'HIGH'

export interface PendingReply extends ReplyHistory {
  risk_level: ReplyRiskLevel
  warnings: string[]
}

export type ReplyReviewResult = PendingReply

export interface MyWorkSummary {
  my_inquiries: number
  pending_follow_ups: number
  overdue_follow_ups: number
  sla_overdue: number
}

export interface MyWork {
  owner: UserSummary
  summary: MyWorkSummary
  inquiries: InquiryListItem[]
  follow_up_tasks: FollowUpTask[]
}
