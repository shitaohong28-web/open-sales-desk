import {SourceTabs,sourceName} from '../workspace/Channel'
import {moment} from '../workspace/service'
import type {Customer} from '../types'
import { ChevronRight, Loader2, Search, X } from 'lucide-react'
import { FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth/AuthContext'
import type { InquiryListItem, InquiryStatus, SlaStatus, User } from '../types'

export const inquiryStatuses: Array<{ value: InquiryStatus; label: string }> = [
  { value: 'NEW', label: '新询盘' },
  { value: 'ANALYZED', label: '已分析' },
  { value: 'PRODUCT_MATCHED', label: '已匹配产品' },
  { value: 'REPLY_DRAFTED', label: '回复草稿' },
  { value: 'REPLIED', label: '已回复' },
  { value: 'FOLLOW_UP', label: '待跟进' },
  { value: 'CLOSED', label: '已关闭' },
]

const statusStyles: Record<InquiryStatus, string> = {
  NEW: 'bg-sky-50 text-sky-700',
  ANALYZED: 'bg-violet-50 text-violet-700',
  PRODUCT_MATCHED: 'bg-indigo-50 text-indigo-700',
  REPLY_DRAFTED: 'bg-amber-50 text-amber-700',
  REPLIED: 'bg-emerald-50 text-emerald-700',
  FOLLOW_UP: 'bg-orange-50 text-orange-700',
  CLOSED: 'bg-slate-100 text-slate-600',
}

const slaStyles: Record<SlaStatus, string> = {
  PENDING: 'bg-amber-50 text-amber-700',
  OVERDUE: 'bg-rose-50 text-rose-700',
  MET: 'bg-emerald-50 text-emerald-700',
}

const slaLabels: Record<SlaStatus, string> = {
  PENDING: '待首次回复',
  OVERDUE: '已逾期',
  MET: '已按时回复',
}

export function StatusBadge({ status }: { status: InquiryStatus }) {
  const label = inquiryStatuses.find((item) => item.value === status)?.label ?? status
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${statusStyles[status]}`}>{label}</span>
}

export default function InquiryInbox() {
  const navigate = useNavigate()
  const [params]=useSearchParams()
  const customer=Number(params.get('customer'))||undefined
  const scope=params.get('scope')||''
  const source=['website','email','manual','ai_service'].includes(params.get('source')||'') ? params.get('source')||'' : ''
  const [contact,setContact]=useState(customer||0)
  const [customers,setCustomers]=useState<Customer[]>([])
  const [showCreate,setCreate]=useState(params.get('new')==='1')
  function setShowCreate(next:boolean){
    setCreate(next)
    if(!next&&params.get('new'))navigate(customer?'/inquiries?customer='+customer:'/inquiries',{replace:true})
  }
  useEffect(()=>{if(showCreate||customer)api.customers().then(setCustomers).catch(()=>setError('无法读取可关联的客户'))},[showCreate,customer])
  const { hasPermission } = useAuth()
  const canAssign = hasPermission('INQUIRY_ASSIGN')
  const [items, setItems] = useState<InquiryListItem[]>([])
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState(params.get('status')||'')
  const [owner, setOwner] = useState('')
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [newContent, setNewContent] = useState('')
  const [creating, setCreating] = useState(false)

  const load = async (signal:AbortSignal) => {
    setLoading(true)
    setError('')
    try {
      const ownerId = owner && owner !== 'unassigned' ? Number(owner) : undefined
      setItems(await api.inquiries(
        search.trim(),
        status,
        canAssign ? ownerId : undefined,
        canAssign && owner === 'unassigned',scope,customer,signal,source,
      ))
    } catch (caught) {
      if(!signal.aborted)setError(caught instanceof Error ? caught.message : '询盘加载失败')
    } finally {
      if(!signal.aborted)setLoading(false)
    }
  }

  useEffect(() => {
    const c=new AbortController()
    const timer=window.setTimeout(()=>load(c.signal),180)
    return ()=>{window.clearTimeout(timer);c.abort()}
  }, [search, status, owner, canAssign, scope, customer, source])

  useEffect(() => {
    if (!canAssign) {
      setUsers([])
      setOwner('')
      return
    }
    api.users()
      .then((result) => setUsers(result.filter((user) => user.status === 'ACTIVE')))
      .catch(() => setUsers([]))
  }, [canAssign])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    if (!newContent.trim()) return
    setCreating(true)
    try {
      const inquiry = await api.createInquiry(newContent.trim(),contact||undefined)
      setNewContent('')
      setCreate(false)
      navigate(`/inquiries/${inquiry.id}`)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '创建询盘失败')
    } finally {
      setCreating(false)
    }
  }

  return (
    <section className="stack">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>

          <h1 className="page-title mt-1">询盘收件箱</h1>
          <p className="page-subtitle">查看客户需求、负责人和首次回复时限。</p>
        </div>
        {hasPermission('TEAM_VIEW') && <Link className="btn-secondary" to="/email-integration">管理渠道与待核对来信</Link>}
      </div>
      <SourceTabs source={source} />
      <div className="switcher">
        <Link className={(!scope&&!customer?'text-link':'dim')+' pb-3'} to={source?'/inquiries?source='+source:'/inquiries'}>全部状态</Link>
        <Link className={(scope==='open'?'text-link':'dim')+' pb-3'} to={source?'/inquiries?scope=open&source='+source:'/inquiries?scope=open'}>待首次回复</Link>
        <Link className={(scope==='won'?'text-link':'dim')+' pb-3'} to={source?'/inquiries?scope=won&source='+source:'/inquiries?scope=won'}>已成交</Link>
      </div>
      {customer&&<div className="notice">{customers.find(c=>c.id===customer)?.company_name||'客户 #'+customer}　<Link className="text-link" to={'/inquiries?new=1&customer='+customer}>为该客户新建询盘</Link>　<Link to="/inquiries" className="text-link">清除筛选</Link></div>}

      <div className="card p-4">
        <div className={`grid gap-3 ${canAssign ? 'md:grid-cols-[minmax(0,1fr)_135px_160px]' : 'md:grid-cols-[minmax(0,1fr)_150px]'}`}>
          <label className="relative min-w-0">
            <Search className="absolute left-3 top-3 text-slate-400" size={18} />
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="搜索客户、国家、产品或询盘内容"
              className="w-full rounded-xl border border-slate-200 py-2.5 pl-10 pr-4 text-sm outline-none focus:border-brand-500"
            />
          </label>
          <select
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm outline-none focus:border-brand-500"
          >
            <option value="">全部状态</option>
            {inquiryStatuses.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
          {canAssign && (
            <select
              value={owner}
              onChange={(event) => setOwner(event.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm outline-none focus:border-brand-500"
              aria-label="按负责人筛选"
            >
              <option value="">全部负责人</option>
              <option value="unassigned">未分配</option>
              {users.map((user) => (
                <option key={user.id} value={user.id}>{user.display_name}</option>
              ))}
            </select>
          )}
        </div>
      </div>

      {error && <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}

      <div className="card overflow-hidden inbox-results">
        <div className="hidden grid-cols-[1.05fr_1.35fr_1fr_0.55fr_0.75fr_0.8fr_32px] gap-4 border-b border-slate-100 bg-slate-50 px-5 py-3 text-xs font-semibold uppercase tracking-wider text-slate-400 lg:grid">
          <span>客户</span><span>产品需求</span><span>负责人 / 首次回复</span><span>来源</span><span>状态</span><span>时间</span><span />
        </div>
        {loading ? (
          <div className="grid min-h-56 place-items-center text-slate-400"><Loader2 className="animate-spin" /></div>
        ) : items.length === 0 ? (
          <div className="grid min-h-56 place-items-center text-sm text-slate-400">没有符合条件的询盘</div>
        ) : items.map((item) => (
          <Link
            key={item.id}
            to={`/inquiries/${item.id}`}
            className="grid gap-3 border-b border-slate-100 px-5 py-4 transition last:border-0 hover:bg-brand-50/40 lg:grid-cols-[1.05fr_1.35fr_1fr_0.55fr_0.75fr_0.8fr_32px] lg:items-center lg:gap-4"
          >
            <div>
              <p className="text-sm font-semibold text-slate-800">{item.customer.company_name || '未关联客户'}</p>
              <p className="mt-1 text-xs text-slate-400">
                {[item.customer.contact_name, item.customer.country].filter(Boolean).join(' · ') || item.source}
              </p>
            </div>
            <p className="line-clamp-2 text-sm text-slate-600">{item.product_requirement}</p>
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-slate-600">
                {item.owner?.display_name || '未分配'}
              </p>
              <span className={`mt-1.5 inline-flex rounded-full px-2 py-0.5 text-[11px] font-medium ${slaStyles[item.sla_status]}`}>
                {slaLabels[item.sla_status]}
              </span>
              {item.sla_deadline && (
                <p className="mt-1 text-[11px] text-slate-400">
                  {moment(item.sla_deadline).toLocaleString('zh-CN')}
                </p>
              )}
            </div>
            <span className={`w-fit rounded-full px-2.5 py-1 text-xs font-medium ${item.source === 'email' ? 'bg-sky-50 text-sky-700' : 'bg-slate-100 text-slate-600'}`}>{sourceName(item.source)}</span>
            <div><StatusBadge status={item.status} /></div>
            <p className="text-xs text-slate-500">{moment(item.created_at).toLocaleString('zh-CN')}</p>
            <ChevronRight className="hidden text-slate-300 md:block" size={18} />
          </Link>
        ))}
      </div>

      {showCreate && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4">
          <form onSubmit={create} className="w-full max-w-xl max-h-[92dvh] overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <div><h2 className="text-lg font-semibold">新建询盘</h2><p className="mt-1 text-sm text-slate-500">可以选择已有客户，也可以先录入原文。</p></div>
              <button type="button" aria-label="关闭" onClick={() => setShowCreate(false)} className="text-slate-400"><X /></button>
            </div>
            <select aria-label="关联客户" className="form-input mt-4" value={contact} onChange={e=>setContact(Number(e.target.value))}>
              <option value={0}>暂不关联客户</option>
              {customers.map(c=><option key={c.id} value={c.id}>{c.company_name} · {c.contact_name}</option>)}
            </select>
            {error&&<p role="alert" className="problem">{error}</p>}
            <textarea
              autoFocus
              value={newContent}
              onChange={(event) => setNewContent(event.target.value)}
              placeholder="粘贴客户原始询盘内容..."
              className="mt-5 min-h-52 w-full rounded-xl border border-slate-200 p-4 text-sm outline-none focus:border-brand-500"
            />
            <div className="mt-5 flex justify-end gap-3">
              <button type="button" className="rounded-xl px-4 py-2.5 text-sm text-slate-600" onClick={() => setShowCreate(false)}>取消</button>
              <button className="btn-primary" disabled={creating || !newContent.trim() || (!!contact&&!customers.some(c=>c.id===contact))}>
                {creating && <Loader2 className="animate-spin" size={17} />}创建并查看
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  )
}
