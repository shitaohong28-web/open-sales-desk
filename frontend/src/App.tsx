import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { ProtectedRoute } from './auth/AuthContext'
import { Shell } from './workspace/Shell'
import Login from './pages/Login'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const InquiryInbox = lazy(() => import('./pages/InquiryInbox'))
const InquiryDetail = lazy(() => import('./pages/InquiryDetail'))
const CustomerManagement = lazy(() => import('./pages/CustomerManagement'))
const FollowUpCenter = lazy(() => import('./pages/FollowUpCenter'))
const ProductManagement = lazy(() => import('./pages/ProductManagement'))
const StudioPage = lazy(() => import('./pages/StudioPage'))
const KnowledgeHub = lazy(() => import('./pages/KnowledgeHub'))
const KnowledgeBase = lazy(() => import('./pages/KnowledgeBase'))
const MyWork = lazy(() => import('./pages/MyWork'))
const ProductIntelligence = lazy(() => import('./pages/ProductIntelligence'))
const ProductKnowledgeCenter = lazy(() => import('./pages/ProductKnowledgeCenter'))
const InquiryAnalysis = lazy(() => import('./pages/InquiryAnalysis'))
const ReplyGenerator = lazy(() => import('./pages/ReplyGenerator'))
const EmailIntegration = lazy(() => import('./pages/EmailIntegration'))
const ApprovalCenter = lazy(() => import('./pages/ApprovalCenter'))
const UserManagement = lazy(() => import('./pages/UserManagement'))
const AuditLog = lazy(() => import('./pages/AuditLog'))
const AIUsageDashboard = lazy(() => import('./pages/AIUsageDashboard'))

function Workspace(){
  const loc=useLocation()
  return <Shell>
    <Suspense fallback={<p role="status" className="empty">正在打开…</p>}>
      <Routes key={loc.pathname+loc.search}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/inquiries" element={<InquiryInbox />} />
        <Route path="/inquiries/:id" element={<InquiryDetail />} />
        <Route path="/customers" element={<CustomerManagement />} />
        <Route path="/follow-ups" element={<FollowUpCenter />} />
        <Route path="/products" element={<ProductManagement />} />
        <Route path="/marketing" element={<StudioPage />} />
        <Route path="/knowledge" element={<KnowledgeHub />} />
        <Route path="/documents" element={<ProtectedRoute permission="KNOWLEDGE_MANAGE"><KnowledgeBase /></ProtectedRoute>} />
        <Route path="/my-work" element={<MyWork />} />
        <Route path="/product-intelligence" element={<ProductIntelligence />} />
        <Route path="/product-knowledge" element={<ProductKnowledgeCenter />} />
        <Route path="/analysis" element={<InquiryAnalysis />} />
        <Route path="/reply" element={<ReplyGenerator />} />
        <Route path="/email" element={<Navigate to="/email-integration" replace />} />
        <Route path="/email-integration" element={<ProtectedRoute permission="TEAM_VIEW"><EmailIntegration /></ProtectedRoute>} />
        <Route path="/approvals" element={<ProtectedRoute permission="REPLY_APPROVE"><ApprovalCenter /></ProtectedRoute>} />
        <Route path="/users" element={<ProtectedRoute permission="USER_VIEW"><UserManagement /></ProtectedRoute>} />
        <Route path="/audit-logs" element={<ProtectedRoute permission="AUDIT_VIEW"><AuditLog /></ProtectedRoute>} />
        <Route path="/ai-usage" element={<ProtectedRoute permission="SYSTEM_CONFIG"><AIUsageDashboard /></ProtectedRoute>} />
        <Route path="/product-marketing" element={<Navigate to={'/marketing'+loc.search} replace />} />
        <Route path="/sales-management" element={<Navigate to="/users" replace />} />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </Suspense>
  </Shell>
}

export default function App(){
  return <Routes>
    <Route path="/login" element={<Login />} />
    <Route path="/*" element={<ProtectedRoute><Workspace /></ProtectedRoute>} />
  </Routes>
}
