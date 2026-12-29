import {ChannelHistory,sourceName} from '../workspace/Channel'
import {moment} from '../workspace/service'
import { ArrowLeft, Bot, Boxes, Loader2, Mail, RefreshCw, UserRound } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth/AuthContext'
import type { InquiryDetail as InquiryDetailType, InquiryStatus, ReplyType, SlaStatus, User } from '../types'
import { inquiryStatuses, StatusBadge } from './InquiryInbox'

const analysisLabels:Record<string,string>={customer_country:'客户国家或地区',product:'产品或型号',requirements:'客户要求',customer_intent:'客户意图',urgency:'紧急程度',key_requirements:'关键需求',suggested_reply:'建议回复',confidence:'置信度',product_name:'产品',quantity:'数量',country:'国家或地区',customer_type:'客户类型',purchase_intent:'采购意向',product_requirement:'产品需求',material:'材质',delivery_time:'交期',budget:'预算',missing_information:'尚需确认',next_action:'下一步',language:'语言',intent:'意图',summary:'摘要',risk_level:'风险',product_type:'产品类别'}
function nextMorning(){
  const d=new Date()
  d.setDate(d.getDate()+1);d.setHours(9,0,0,0)
  return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)
}
export default function InquiryDetail() {
  const { id } = useParams()
  const { user: currentUser, hasPermission } = useAuth()
  const canAssign = hasPermission('INQUIRY_ASSIGN')
  const inquiryId = Number(id)
  const [detail, setDetail] = useState<InquiryDetailType | null>(null)
  const [loading, setLoading] = useState(true)
  const [action, setAction] = useState('')
  const [error, setError] = useState('')
  const [adding,setAdding]=useState(false)
  const [task,setTask]=useState('')
  const [when,setWhen]=useState(nextMorning)
  const [added,setAdded]=useState(false)
  const [replyType, setReplyType] = useState<ReplyType>('initial')
  const [users, setUsers] = useState<User[]>([])

  const load = async () => {
    if (!Number.isInteger(inquiryId)) return
    setLoading(true)
    try {
      setDetail(await api.inquiry(inquiryId))
      setError('')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '询盘加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [inquiryId])
  useEffect(() => {
    if (!canAssign) {
      setUsers([])
      return
    }
    api.users().then(setUsers).catch(() => setUsers([]))
  }, [canAssign])

  const run = async (name: string, operation: () => Promise<unknown>) => {
    setAction(name)
    setError('')
    try {
      await operation()
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '操作失败')
    } finally {
      setAction('')
    }
  }

  if (loading && !detail) {
    return <div className="grid min-h-[60vh] place-items-center text-slate-400"><Loader2 className="animate-spin" /></div>
  }
  if (!detail) {
    return <div className="card p-8"><p className="text-rose-600">{error || '询盘不存在'}</p><Link to="/inquiries" className="mt-4 inline-block text-brand-600">返回询盘列表</Link></div>
  }

  const analysis = detail.analysis_result
  const generateReply = async () => {
    let products = detail.matched_products
    if (!products.length) {
      products = await api.matchProducts(detail.content, detail.id)
    }
    await api.generateReply(detail.content, products, replyType, 'English', 'professional', detail.id)
  }

  return (
    <section className="space-y-6">
      <div>
        <Link to="/inquiries" className="mb-4 inline-flex items-center gap-2 text-sm text-slate-500 hover:text-brand-600"><ArrowLeft size={16} />返回询盘收件箱</Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-brand-600">询盘 #{detail.id}</p>
            <h1 className="page-title mt-1">{detail.customer.company_name || '未关联客户询盘'}</h1>
            <p className="page-subtitle">
              {moment(detail.created_at).toLocaleString('zh-CN')} · 来源　{sourceName(detail.source)}
              {currentUser ? ` · 当前用户：${currentUser.display_name}` : ''}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-3">
            <div className="text-right">
              <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${slaStyle(detail.sla_status)}`}>
                {slaLabel(detail.sla_status)}
              </span>
              {detail.sla_deadline && (
                <p className="mt-1 text-[11px] text-slate-400">
                  截止 {moment(detail.sla_deadline).toLocaleString('zh-CN')}
                </p>
              )}
            </div>
            {canAssign ? (
              <select
                value={detail.owner_id ?? ''}
                onChange={(event) => run(
                  'owner',
                  () => api.updateInquiryOwner(
                    detail.id,
                    event.target.value ? Number(event.target.value) : null,
                  ),
                )}
                disabled={action === 'owner'}
                aria-label="分配询盘负责人"
                className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none"
              >
                <option value="">未分配负责人</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id} disabled={user.status === 'DISABLED'}>
                    {user.display_name}{user.status === 'DISABLED' ? '（已停用）' : ''}
                  </option>
                ))}
              </select>
            ) : (
              <span className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-600">
                负责人：{detail.owner?.display_name || '未分配'}
              </span>
            )}
            <StatusBadge status={detail.status} />
            <select
              value={detail.status}
              onChange={(event) => run('status', () => api.updateInquiryStatus(detail.id, event.target.value as InquiryStatus))}
              disabled={action === 'status'}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none"
            >
              {inquiryStatuses.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          </div>
        </div>
      </div>

      <div className="sheet">
        <div className="group-actions">
          <button className="action primary" onClick={()=>{setAdding(!adding);setAdded(false)}} disabled={!!action}>{adding?'取消新建':'安排跟进'}</button>
          <Link className="action" to="/follow-ups">查看任务</Link>
          <Link className="action" to={detail.matched_products[0]?.model_number?'/knowledge?q='+encodeURIComponent(detail.matched_products[0].model_number):'/knowledge'}>查资料</Link>
          {hasPermission('REPLY_APPROVE')&&<Link className="action" to="/approvals">回复审批</Link>}
          {added&&<span className="chip mint" role="status">跟进任务已创建</span>}
        </div>
        {adding&&<form className="compose-task" onSubmit={e=>{e.preventDefault()
          if(action||!task.trim()||!when)return
          void run('follow',async()=>{
            await api.createFollowUp({inquiry_id:detail.id,title:task.trim(),priority:'MEDIUM',due_date:new Date(when).toISOString().slice(0,19)})
            setTask('');setAdding(false);setAdded(true)
          })
        }}>
          <label>跟进内容<input autoFocus className="form-input" value={task} maxLength={160} onChange={e=>setTask(e.target.value)} required placeholder="例如，确认样品需求"/></label>
          <label>截止时间（本地）<input type="datetime-local" className="form-input" value={when} onChange={e=>setWhen(e.target.value)} required/></label>
          <button className="action primary" disabled={!!action||!task.trim()||!when}>保存任务</button>
        </form>}
      </div>

      {error && <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}

      <div className="grid gap-6 xl:grid-cols-[0.8fr_1.2fr]">
        <div className="space-y-6">
          <Panel icon={<UserRound size={19} />} title="客户信息">
            <Info label="公司" value={detail.customer.company_name || '未关联'} />
            <Info label="联系人" value={detail.customer.contact_name || '待确认'} />
            <Info label="邮箱" value={detail.customer.email || '待确认'} />
            <Info label="国家" value={detail.customer.country || '待确认'} />
            <Info label="负责人" value={detail.owner?.display_name || '未分配'} />
            <Info
              label="首次响应"
              value={detail.first_response_at
                ? moment(detail.first_response_at).toLocaleString('zh-CN')
                : '尚未响应'}
            />
          </Panel>

          <Panel icon={<Mail size={19} />} title="原始询盘">
            <p className="whitespace-pre-wrap text-sm leading-6 text-slate-700">{detail.content}</p>
          </Panel>

          <ChannelHistory key={detail.id} id={detail.id} />

          <Panel icon={<Bot size={19} />} title="AI 分析结果">
            {Object.keys(analysis).length ? (
              <div className="space-y-3">
                {Object.entries(analysis).map(([key, value]) => (
                  <Info key={key} label={analysisLabels[key]||key.replace(/_/g, ' ')} value={formatValue(value,key)} />
                ))}
              </div>
            ) : <p className="text-sm text-slate-400">尚未分析</p>}
            <button
              onClick={() => run('analyze', () => api.analyzeExistingInquiry(detail.id))}
              disabled={Boolean(action)}
              className="mt-4 flex items-center gap-2 text-sm font-medium text-brand-600"
            >
              {action === 'analyze' ? <Loader2 className="animate-spin" size={16} /> : <RefreshCw size={16} />}
              {Object.keys(analysis).length ? '重新分析' : '开始 AI 分析'}
            </button>
          </Panel>
        </div>

        <div className="space-y-6">
          <Panel icon={<Boxes size={19} />} title="匹配产品">
            {detail.matched_products.length ? (
              <div className="grid gap-3 md:grid-cols-2">
                {detail.matched_products.map((product) => (
                  <div key={product.product_id} className="rounded-xl border border-slate-100 bg-slate-50 p-4">
                    <p className="font-semibold text-slate-800">{product.product_name}</p>
                    {!product.product_name?.includes(product.model_number)&&<p className="mt-1 text-sm text-brand-600">{product.model_number}</p>}
                    <p className="mt-2 text-xs leading-5 text-slate-500">{product.match_reason}</p>
                    <div className="group-actions mt-2"><span className="chip mint">{product.match_reason.startsWith('型号完全匹配')?'精确型号':'相关度 '+product.match_score+' 分'}</span>
                      <Link className="text-link" to={'/products?id='+product.product_id}>查产品</Link>
                      <Link className="text-link" to={'/marketing?product='+product.product_id}>制作文案</Link>
                    </div>
                  </div>
                ))}
              </div>
            ) : <p className="text-sm text-slate-400">尚未匹配产品</p>}
            <button
              onClick={() => run('match', () => api.matchProducts(detail.content, detail.id))}
              disabled={Boolean(action)}
              className="mt-4 flex items-center gap-2 text-sm font-medium text-brand-600"
            >
              {action === 'match' ? <Loader2 className="animate-spin" size={16} /> : <RefreshCw size={16} />}
              {detail.matched_products.length ? '重新匹配' : '开始产品匹配'}
            </button>
          </Panel>

          <Panel icon={<Mail size={19} />} title="AI 回复与历史版本">
            <div className="flex flex-wrap gap-3">
              <select value={replyType} onChange={(event) => setReplyType(event.target.value as ReplyType)} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm">
                <option value="initial">首次回复</option>
                <option value="follow_up">跟进回复</option>
                <option value="product_introduction">产品介绍</option>
                <option value="requirement_confirmation">需求确认</option>
              </select>
              <button className="btn-primary" disabled={Boolean(action)} onClick={() => run('reply', generateReply)}>
                {action === 'reply' ? <Loader2 className="animate-spin" size={17} /> : <Bot size={17} />}生成并保存草稿
              </button>
            </div>

            <div className="mt-5 space-y-4">
              {detail.replies.length === 0 ? <p className="text-sm text-slate-400">暂无回复历史</p> : detail.replies.map((reply) => (
                <details key={reply.id} className="rounded-xl border border-slate-100 bg-slate-50 p-4" open={reply.version === detail.replies[0].version}>
                  <summary className="cursor-pointer list-none">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div><p className="font-medium text-slate-800">V{reply.version} · {reply.subject}</p><p className="mt-1 text-xs text-slate-400">{reply.created_by} · {moment(reply.created_at).toLocaleString('zh-CN')}</p></div>
                      <span className="rounded-full bg-white px-2.5 py-1 text-xs text-slate-500">{reply.reply_type}</span>
                    </div>
                  </summary>
                  <p className="mt-4 whitespace-pre-wrap border-t border-slate-200 pt-4 text-sm leading-6 text-slate-700">{reply.body}</p>
                  {reply.knowledge_sources.length > 0 && (
                    <div className="mt-4 space-y-2 border-t border-slate-200 pt-4">
                      <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">引用依据</p>
                      {reply.knowledge_sources.map((source) => (
                        <div key={`${source.document_name}-${source.chunk_id}`} className="rounded-lg bg-indigo-50 p-3">
                          <p className="text-xs font-semibold text-indigo-800">{source.document_name} · 片段 #{source.chunk_id} · {source.category} · {source.importance}</p>
                          <p className="mt-1 text-xs leading-5 text-indigo-700">{source.content}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </details>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </section>
  )
}

function Panel({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return <div className="card p-6"><div className="mb-5 flex items-center gap-2 text-slate-800"><span className="text-brand-600">{icon}</span><h2 className="font-semibold">{title}</h2></div>{children}</div>
}

function Info({ label, value }: { label: string; value: string }) {
  return <div className="grid grid-cols-[minmax(72px,26%)_minmax(0,1fr)] gap-3 border-b border-slate-100 py-2.5 text-sm last:border-0"><span className="text-slate-400">{label}</span><span className="whitespace-pre-line break-words text-slate-700">{value}</span></div>
}

function formatValue(value: unknown,key: string): string {
  if(key==='urgency')return ({high:'紧急',medium:'一般',low:'不紧急'} as Record<string,string>)[String(value).toLowerCase()]||String(value||'未提及')
  if(key==='product'&&value==='Product not specified')return '未指明产品'
  if (Array.isArray(value)) return value.join('、')
  if (value === null || value === undefined || value === '') return '未提及'
  return String(value)
}

function slaStyle(status: SlaStatus): string {
  if (status === 'OVERDUE') return 'bg-rose-50 text-rose-700'
  if (status === 'MET') return 'bg-emerald-50 text-emerald-700'
  return 'bg-amber-50 text-amber-700'
}

function slaLabel(status: SlaStatus): string {
  if (status === 'OVERDUE') return '首次回复已逾期'
  if (status === 'MET') return '已按时回复'
  return '待首次回复'
}
