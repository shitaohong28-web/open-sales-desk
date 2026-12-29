import {
  AlertCircle,
  AlarmClock,
  ChevronRight,
  Inbox,
  ListTodo,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth/AuthContext'
import type {
  FollowUpPriority,
  FollowUpStatus,
  InquiryStatus,
  MyWork as MyWorkData,
  SlaStatus,
} from '../types'

const inquiryStatusLabels: Record<InquiryStatus, string> = {
  NEW: '新询盘',
  ANALYZED: '已分析',
  PRODUCT_MATCHED: '已匹配产品',
  REPLY_DRAFTED: '回复草稿',
  REPLIED: '已回复',
  FOLLOW_UP: '待跟进',
  CLOSED: '已关闭',
}

const inquiryStatusStyles: Record<InquiryStatus, string> = {
  NEW: 'bg-sky-50 text-sky-700',
  ANALYZED: 'bg-violet-50 text-violet-700',
  PRODUCT_MATCHED: 'bg-indigo-50 text-indigo-700',
  REPLY_DRAFTED: 'bg-amber-50 text-amber-700',
  REPLIED: 'bg-emerald-50 text-emerald-700',
  FOLLOW_UP: 'bg-orange-50 text-orange-700',
  CLOSED: 'bg-slate-100 text-slate-600',
}

const slaLabels: Record<SlaStatus, string> = {
  PENDING: 'SLA 待响应',
  OVERDUE: 'SLA 已逾期',
  MET: 'SLA 已达成',
}

const slaStyles: Record<SlaStatus, string> = {
  PENDING: 'border-amber-100 bg-amber-50 text-amber-700',
  OVERDUE: 'border-rose-100 bg-rose-50 text-rose-700',
  MET: 'border-emerald-100 bg-emerald-50 text-emerald-700',
}

const priorityLabels: Record<FollowUpPriority, string> = {
  HIGH: '高',
  MEDIUM: '中',
  LOW: '低',
}

const priorityStyles: Record<FollowUpPriority, string> = {
  HIGH: 'bg-rose-50 text-rose-700',
  MEDIUM: 'bg-amber-50 text-amber-700',
  LOW: 'bg-slate-100 text-slate-600',
}

const taskStatusLabels: Record<FollowUpStatus, string> = {
  PENDING: '待处理',
  OVERDUE: '已逾期',
  COMPLETED: '已完成',
}

const taskStatusStyles: Record<FollowUpStatus, string> = {
  PENDING: 'bg-sky-50 text-sky-700',
  OVERDUE: 'bg-rose-50 text-rose-700',
  COMPLETED: 'bg-emerald-50 text-emerald-700',
}

export default function MyWork() {
  const { user } = useAuth()
  const [work, setWork] = useState<MyWorkData | null>(null)
  const [workLoading, setWorkLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setWorkLoading(true)
    setError('')
    try {
      setWork(await api.myWork())
    } catch (caught) {
      setWork(null)
      setError(caught instanceof Error ? caught.message : '个人工作台加载失败')
    } finally {
      setWorkLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [user?.id])

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-brand-600">PERSONAL WORKSPACE</p>
          <h1 className="page-title mt-1">我的工作</h1>
          <p className="page-subtitle">
            基于当前登录身份，集中查看我负责的询盘、SLA 和跟进任务。
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={workLoading}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-600 transition hover:border-brand-300 hover:text-brand-700 disabled:opacity-60"
        >
          <RefreshCw className={workLoading ? 'animate-spin' : ''} size={16} />
          刷新
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-brand-100 bg-brand-50 px-4 py-3">
        <p className="flex items-center gap-2 text-sm text-brand-800">
          <ShieldCheck size={18} />
          数据范围由JWT登录用户确定，不能在浏览器中切换为其他销售人员。
        </p>
        {user && (
          <span className="text-xs font-medium text-brand-700">
            {user.display_name} · {user.role}
          </span>
        )}
      </div>

      {error && (
        <p className="flex items-center gap-2 rounded-xl border border-rose-100 bg-rose-50 p-4 text-sm text-rose-700">
          <AlertCircle size={17} />
          {error}
        </p>
      )}

      {workLoading && !work ? (
        <div className="card grid min-h-80 place-items-center text-slate-400">
          <Loader2 className="animate-spin" size={28} />
        </div>
      ) : work ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-slate-800">
                {work.owner.display_name}的工作队列
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                @{work.owner.username} · {work.owner.email}
              </p>
            </div>
            <span className={`rounded-full px-3 py-1.5 text-xs font-medium ${
              work.owner.status === 'ACTIVE'
                ? 'bg-emerald-50 text-emerald-700'
                : 'bg-slate-100 text-slate-500'
            }`}>
              {work.owner.status === 'ACTIVE' ? '启用' : '已停用'}
            </span>
          </div>

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <SummaryCard
              icon={<Inbox size={20} />}
              label="负责询盘"
              value={work.summary.my_inquiries}
              color="bg-sky-50 text-sky-700"
            />
            <SummaryCard
              icon={<ListTodo size={20} />}
              label="待跟进任务"
              value={work.summary.pending_follow_ups}
              color="bg-indigo-50 text-indigo-700"
            />
            <SummaryCard
              icon={<AlarmClock size={20} />}
              label="逾期跟进"
              value={work.summary.overdue_follow_ups}
              color="bg-orange-50 text-orange-700"
            />
            <SummaryCard
              icon={<AlertCircle size={20} />}
              label="SLA 逾期"
              value={work.summary.sla_overdue}
              color="bg-rose-50 text-rose-700"
            />
          </div>

          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <div>
                <h2 className="font-semibold text-slate-800">负责询盘</h2>
                <p className="mt-1 text-xs text-slate-400">
                  负责人和 SLA 状态由工作队列数据提供。
                </p>
              </div>
              <span className="rounded-full bg-sky-50 px-2.5 py-1 text-xs font-medium text-sky-700">
                {work.inquiries.length} 条
              </span>
            </div>
            <div className="hidden grid-cols-[minmax(180px,1fr)_minmax(220px,1.4fr)_minmax(135px,0.75fr)_minmax(150px,0.85fr)_32px] gap-4 border-b border-slate-100 bg-slate-50 px-5 py-3 text-xs font-semibold uppercase tracking-wider text-slate-400 lg:grid">
              <span>客户 / 负责人</span>
              <span>产品需求</span>
              <span>询盘状态</span>
              <span>SLA</span>
              <span />
            </div>
            {work.inquiries.length === 0 ? (
              <div className="grid min-h-44 place-items-center px-6 text-sm text-slate-400">
                暂无负责询盘
              </div>
            ) : (
              work.inquiries.map((inquiry) => (
                <Link
                  key={inquiry.id}
                  to={`/inquiries/${inquiry.id}`}
                  className="grid gap-4 border-b border-slate-100 px-5 py-4 transition last:border-0 hover:bg-brand-50/40 lg:grid-cols-[minmax(180px,1fr)_minmax(220px,1.4fr)_minmax(135px,0.75fr)_minmax(150px,0.85fr)_32px] lg:items-center"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-slate-800">
                      {inquiry.customer.company_name || '未关联客户'}
                    </p>
                    <p className="mt-1 truncate text-xs text-slate-400">
                      {inquiry.customer.contact_name || inquiry.customer.email || '客户信息待完善'}
                    </p>
                    <p className="mt-1 truncate text-xs text-brand-600">
                      负责人：{inquiry.owner?.display_name || '未分配'}
                    </p>
                  </div>
                  <p className="line-clamp-2 text-sm leading-6 text-slate-600">
                    {inquiry.product_requirement || inquiry.content || '暂无产品需求'}
                  </p>
                  <div>
                    <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${
                      inquiryStatusStyles[inquiry.status]
                    }`}>
                      {inquiryStatusLabels[inquiry.status]}
                    </span>
                  </div>
                  <div>
                    <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-medium ${
                      slaStyles[inquiry.sla_status]
                    }`}>
                      {slaLabels[inquiry.sla_status]}
                    </span>
                    <p className={`mt-2 text-xs ${
                      inquiry.sla_status === 'OVERDUE'
                        ? 'font-medium text-rose-600'
                        : 'text-slate-400'
                    }`}>
                      {inquiry.sla_deadline
                        ? formatTime(inquiry.sla_deadline)
                        : '暂无截止时间'}
                    </p>
                  </div>
                  <ChevronRight className="hidden text-slate-300 lg:block" size={18} />
                </Link>
              ))
            )}
          </div>

          <div className="card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <div>
                <h2 className="font-semibold text-slate-800">跟进任务</h2>
                <p className="mt-1 text-xs text-slate-400">
                  按截止时间关注待处理和逾期任务。
                </p>
              </div>
              <span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700">
                {work.follow_up_tasks.length} 条
              </span>
            </div>
            <div className="hidden grid-cols-[minmax(180px,1fr)_minmax(220px,1.3fr)_90px_110px_minmax(145px,0.85fr)_32px] gap-4 border-b border-slate-100 bg-slate-50 px-5 py-3 text-xs font-semibold uppercase tracking-wider text-slate-400 lg:grid">
              <span>客户 / 负责人</span>
              <span>任务</span>
              <span>优先级</span>
              <span>状态</span>
              <span>截止时间</span>
              <span />
            </div>
            {work.follow_up_tasks.length === 0 ? (
              <div className="grid min-h-44 place-items-center px-6 text-sm text-slate-400">
                暂无跟进任务
              </div>
            ) : (
              work.follow_up_tasks.map((task) => (
                <Link
                  key={task.id}
                  to={`/inquiries/${task.inquiry_id}`}
                  className="grid gap-4 border-b border-slate-100 px-5 py-4 transition last:border-0 hover:bg-brand-50/40 lg:grid-cols-[minmax(180px,1fr)_minmax(220px,1.3fr)_90px_110px_minmax(145px,0.85fr)_32px] lg:items-center"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-slate-800">
                      {task.customer.company_name || '未关联客户'}
                    </p>
                    <p className="mt-1 truncate text-xs text-slate-400">
                      {task.customer.contact_name || task.customer.email || '客户信息待完善'}
                    </p>
                    <p className="mt-1 truncate text-xs text-brand-600">
                      负责人：{task.owner?.display_name || work.owner.display_name || '未分配'}
                    </p>
                  </div>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-slate-700">{task.title}</p>
                    <p className="mt-1 line-clamp-2 text-xs leading-5 text-slate-400">
                      {task.description || task.inquiry_content || '暂无任务说明'}
                    </p>
                  </div>
                  <div>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                      priorityStyles[task.priority]
                    }`}>
                      {priorityLabels[task.priority]}优先级
                    </span>
                  </div>
                  <div>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                      taskStatusStyles[task.status]
                    }`}>
                      {taskStatusLabels[task.status]}
                    </span>
                  </div>
                  <p className={`text-xs ${
                    task.status === 'OVERDUE'
                      ? 'font-semibold text-rose-600'
                      : 'text-slate-500'
                  }`}>
                    {formatTime(task.due_date)}
                  </p>
                  <ChevronRight className="hidden text-slate-300 lg:block" size={18} />
                </Link>
              ))
            )}
          </div>
        </>
      ) : (
        <div className="card grid min-h-64 place-items-center px-6 text-center">
          <div>
            <AlertCircle className="mx-auto text-rose-200" size={46} />
            <p className="mt-3 text-sm text-slate-500">工作队列暂时无法显示</p>
          </div>
        </div>
      )}
    </section>
  )
}

function SummaryCard({
  icon,
  label,
  value,
  color,
}: {
  icon: React.ReactNode
  label: string
  value: number
  color: string
}) {
  return (
    <article className="card flex items-center gap-4 p-5">
      <span className={`grid h-11 w-11 place-items-center rounded-xl ${color}`}>
        {icon}
      </span>
      <div>
        <p className="text-2xl font-bold text-slate-800">{value}</p>
        <p className="mt-1 text-sm text-slate-500">{label}</p>
      </div>
    </article>
  )
}

function formatTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}
