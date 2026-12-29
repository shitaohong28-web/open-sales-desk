import type {
  AIModelConfig,
  AIUsageSummary,
  AnalysisResult,
  AuditLog,
  AuthStatus,
  AuthUser,
  Customer,
  DashboardStats,
  FollowUpPriority,
  FollowUpStatus,
  FollowUpTask,
  InquiryDetail,
  InquiryListItem,
  InquiryStatus,
  KnowledgeDocument,
  KnowledgeChunk,
  KnowledgeSearchResult,
  LoginResponse,
  RetrievalMode,
  Product,
  ProductInput,
  ProductMatch,
  ProductSalesMetric,
  CountryProducts,
  ProductRecommendation,
  ProductCompleteness,
  ProductKnowledgeProfile,
  ProductFAQ,
  ProductMarketingContent,
  PendingReply,
  MyWork,
  ReplyReviewResult,
  ReplyReviewStatus,
  ReplyResult,
  ReplyType,
  ReplyHistory,
  StructuredAnalysisResult,
  User,
  UserRole,
  UserStatus,
} from './types'
import {
  clearAccessToken,
  getAccessToken,
  notifyUnauthorized,
} from './auth/token'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '/api'

// Credentials are accepted only by the same local application that served this page.
export function saveLocalSettings<T>(path: string, payload: object) {
  const target = new URL(API_BASE + path, window.location.href)
  if (!['127.0.0.1', 'localhost', '[::1]'].includes(target.hostname) ||
      target.origin !== window.location.origin) {
    throw new Error('请从本机工作台打开设置，未提交凭据。')
  }
  return request<T>(path, {
    method: 'POST', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
  })
}

interface RequestPolicy {
  auth?: boolean
  handleUnauthorized?: boolean
}

export class ApiError extends Error {
  readonly status: number
  readonly payload: unknown

  constructor(status: number, message: string, payload: unknown = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.payload = payload
  }
}

export async function request<T>(
  path: string,
  options?: RequestInit,
  policy: RequestPolicy = {},
): Promise<T> {
  const headers = new Headers(options?.headers)
  const token = getAccessToken()
  if (policy.auth !== false && token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })
  if (!response.ok) {
    const payload = await readResponsePayload(response)
    const detail = extractErrorDetail(payload) || `请求失败：${response.status}`

    if (response.status === 401 && policy.handleUnauthorized !== false) {
      clearAccessToken()
      notifyUnauthorized()
    }
    throw new ApiError(response.status, detail, payload)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

async function readResponsePayload(response: Response): Promise<unknown> {
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('application/json')) {
    try {
      return await response.json()
    } catch {
      return null
    }
  }
  try {
    return await response.text()
  } catch {
    return null
  }
}

function extractErrorDetail(payload: unknown): string {
  if (typeof payload === 'string') return payload
  if (!payload || typeof payload !== 'object') return ''

  const detail = (payload as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === 'object' && 'msg' in item) {
          return String((item as { msg: unknown }).msg)
        }
        return String(item)
      })
      .join('；')
  }
  return ''
}

export const api = {
  health: () => request<{ status: string; message: string }>('/health'),
  aiUsage: () => request<AIUsageSummary>('/ai/usage'),
  aiModels: () => request<AIModelConfig[]>('/ai/models'),
  authStatus: () =>
    request<AuthStatus>('/auth/status', undefined, {
      auth: false,
      handleUnauthorized: false,
    }),
  login: (username: string, password: string) =>
    request<LoginResponse>(
      '/auth/login',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ username, password }).toString(),
      },
      { auth: false, handleUnauthorized: false },
    ),
  bootstrapAuth: (payload: {
    setup_code?: string
    workspace_name?: string
    username: string
    password: string
    display_name: string
    email: string
  }) =>
    request<LoginResponse>(
      '/auth/bootstrap',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
      { auth: false, handleUnauthorized: false },
    ),
  me: () => request<AuthUser>('/auth/me'),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  dashboard: () => request<DashboardStats>('/dashboard/stats'),
  hotProducts: (limit = 20) => request<ProductSalesMetric[]>(`/product-intelligence/hot-products?limit=${limit}`),
  countryProducts: () => request<CountryProducts[]>('/product-intelligence/country-products'),
  recommendProducts: (inquiryId: number) => request<ProductRecommendation[]>(
    '/product-intelligence/recommend', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ inquiry_id: inquiryId }),
    },
  ),
  customers: () => request<Customer[]>('/customers'),
  users: () => request<User[]>('/users'),
  createUser: (payload: {
    username: string
    display_name: string
    email: string
    role: UserRole
    password: string
  }) =>
    request<User>('/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateUser: (
    id: number,
    payload: Partial<{
      display_name: string
      email: string
      role: UserRole
      status: UserStatus
    }>,
  ) =>
    request<User>(`/users/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  myWork: () => request<MyWork>('/my-work'),
  pendingReplies: () => request<PendingReply[]>('/replies/pending'),
  reviewReply: (
    id: number,
    payload: { status: ReplyReviewStatus; review_note?: string },
  ) =>
    request<ReplyReviewResult>(`/replies/${id}/review`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  products: (search = '') =>
    request<Product[]>(`/products${search ? `?search=${encodeURIComponent(search)}` : ''}`),
  productCompleteness: () => request<ProductCompleteness[]>('/products/knowledge-completeness'),
  productKnowledge: (id: number) => request<ProductKnowledgeProfile>(`/products/${id}/knowledge`),
  generateProductKnowledge: (id: number) => request<ProductKnowledgeProfile>(`/products/${id}/knowledge/generate`, { method: 'POST' }),
  updateProductKnowledge: (id: number, payload: Partial<ProductKnowledgeProfile>) => request<ProductKnowledgeProfile>(`/products/${id}/knowledge`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }),
  productFaqs: (id: number) => request<ProductFAQ[]>(`/products/${id}/faqs`),
  createProductFaq: (id: number, payload: {question:string; answer:string; category:string}) => request<ProductFAQ>(`/products/${id}/faqs`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({...payload, source_type:'MANUAL'}) }),
  updateProductFaq: (id: number, payload: {question?:string; answer?:string; category?:string}) => request<ProductFAQ>(`/product-faqs/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }),
  deleteProductFaq: (id: number) => request<void>(`/product-faqs/${id}`, { method: 'DELETE' }),
  productMarketing: (id: number) => request<ProductMarketingContent[]>(`/products/${id}/marketing`),
  generateProductMarketing: (id: number, contentType: ProductMarketingContent['content_type'], language: string) => request<ProductMarketingContent>(`/products/${id}/marketing/generate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({content_type:contentType, language, include_rag:false}) }),
  updateProductMarketing: (id: number, payload: {title?:string;content?:string}) => request<ProductMarketingContent>(`/product-marketing/contents/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }),
  product: (id: number) => request<Product>(`/products/${id}`),
  createProduct: (payload: ProductInput) =>
    request<Product>('/products', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateProduct: (id: number, payload: ProductInput) =>
    request<Product>(`/products/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteProduct: (id: number) => request<void>(`/products/${id}`, { method: 'DELETE' }),
  matchProducts: (requirementText: string, inquiryId?: number) =>
    request<ProductMatch[]>('/products/match', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        requirement_text: requirementText,
        limit: 5,
        inquiry_id: inquiryId,
      }),
    }),
  generateReply: (
    inquiryText: string,
    matchedProducts: ProductMatch[],
    replyType: ReplyType,
    language = 'English',
    tone = 'professional',
    inquiryId?: number,
  ) =>
    request<ReplyResult>('/reply/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        inquiry_id: inquiryId,
        inquiry_text: inquiryText,
        matched_products: matchedProducts,
        reply_type: replyType,
        language,
        tone,
      }),
    }),
  inquiries: (
    search = '',
    status = '',
    ownerId?: number,
    unassigned = false,
    scope = '', customerId?: number, signal?: AbortSignal, source = '',
  ) => {
    const params = new URLSearchParams()
    if(scope) params.set('scope', scope)
    if(customerId) params.set('customer_id',String(customerId))
    if(source) params.set('source',source)
    if (search) params.set('search', search)
    if (status) params.set('status', status)
    if (ownerId) params.set('owner_id', String(ownerId))
    if (unassigned) params.set('unassigned', 'true')
    const query = params.toString()
    return request<InquiryListItem[]>('/inquiries'+(query?'?'+query:''),{signal})
  },
  inquiry: (id: number) => request<InquiryDetail>(`/inquiries/${id}`),
  createInquiry: (content: string, customerId?: number) =>
    request<InquiryListItem>('/inquiries', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content, customer_id: customerId, source: 'manual' }),
    }),
  analyzeExistingInquiry: (id: number) =>
    request<StructuredAnalysisResult>(`/inquiries/${id}/analyze`, { method: 'POST' }),
  updateInquiryStatus: (id: number, status: InquiryStatus) =>
    request<InquiryListItem>(`/inquiries/${id}/status`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }),
  updateInquiryOwner: (id: number, ownerId: number | null) =>
    request<InquiryListItem>(`/inquiries/${id}/owner`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ owner_id: ownerId }),
    }),
  inquiryReplies: (id: number) => request<ReplyHistory[]>(`/inquiries/${id}/replies`),
  saveInquiryReply: (
    id: number,
    payload: { subject: string; body: string; reply_type: string; created_by?: string },
  ) =>
    request<ReplyHistory>(`/inquiries/${id}/replies`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  followUps: (
    status = '',
    priority = '',
    sortBy = 'due_date',
    sortOrder = 'asc',
  ) => {
    const params = new URLSearchParams({ sort_by: sortBy, sort_order: sortOrder })
    if (status) params.set('status', status)
    if (priority) params.set('priority', priority)
    return request<FollowUpTask[]>(`/follow-ups?${params}`)
  },
  followUp: (id: number) => request<FollowUpTask>(`/follow-ups/${id}`),
  createFollowUp: (payload: {
    inquiry_id: number
    title: string
    description?: string
    priority: FollowUpPriority
    status?: FollowUpStatus
    due_date: string
  }) =>
    request<FollowUpTask>('/follow-ups', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateFollowUp: (
    id: number,
    payload: Partial<Pick<FollowUpTask, 'title' | 'description' | 'priority' | 'status' | 'due_date'>>,
  ) =>
    request<FollowUpTask>(`/follow-ups/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteFollowUp: (id: number) => request<void>(`/follow-ups/${id}`, { method: 'DELETE' }),
  analyze: (content: string, file?: File) => {
    const body = new FormData()
    body.append('content', content)
    if (file) body.append('file', file)
    return request<AnalysisResult>('/inquiries/analyze', { method: 'POST', body })
  },
  analyzeInquiry: (inquiryText: string) =>
    request<StructuredAnalysisResult>('/inquiry/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ inquiry_text: inquiryText }),
    }),
  knowledgeDocuments: () => request<KnowledgeDocument[]>('/knowledge/documents'),
  uploadKnowledge: (file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<KnowledgeDocument>('/knowledge/upload', {
      method: 'POST',
      body,
    })
  },
  deleteKnowledgeDocument: (id: number) =>
    request<void>(`/knowledge/documents/${id}`, { method: 'DELETE' }),
  updateKnowledgeDocument: (id: number, is_active: boolean) =>
    request<KnowledgeDocument>(`/knowledge/documents/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ is_active }),
    }),
  knowledgeChunks: (documentId: number) =>
    request<KnowledgeChunk[]>(`/knowledge/documents/${documentId}/chunks`),
  updateKnowledgeChunk: (id: number, content: string) =>
    request<KnowledgeChunk>(`/knowledge/chunks/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    }),
  regenerateKnowledgeEmbeddings: (documentId: number) =>
    request<KnowledgeDocument>(`/knowledge/documents/${documentId}/embeddings/regenerate`, {
      method: 'POST',
    }),
  searchKnowledge: (query: string, category = '', mode: RetrievalMode = 'hybrid') =>
    request<KnowledgeSearchResult[]>('/knowledge/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, limit: 10, category: category || null, mode }),
    }),
  auditLogs: (filters: {
    userId?: number
    action?: string
    startDate?: string
    endDate?: string
  } = {}) => {
    const params = new URLSearchParams()
    if (filters.userId) params.set('user_id', String(filters.userId))
    if (filters.action) params.set('action', filters.action)
    if (filters.startDate) params.set('start_date', filters.startDate)
    if (filters.endDate) params.set('end_date', filters.endDate)
    const query = params.toString()
    return request<AuditLog[]>(`/audit-logs${query ? `?${query}` : ''}`)
  },
}
