import {moment} from '../workspace/service'
import { CalendarClock, Check, Loader2, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import type { FollowUpPriority, FollowUpStatus, FollowUpTask } from '../types'

const priorityStyle: Record<FollowUpPriority, string> = {
  HIGH: 'bg-rose-50 text-rose-700',
  MEDIUM: 'bg-amber-50 text-amber-700',
  LOW: 'bg-slate-100 text-slate-600',
}

const statusStyle: Record<FollowUpStatus, string> = {
  PENDING: 'bg-sky-50 text-sky-700',
  COMPLETED: 'bg-emerald-50 text-emerald-700',
  OVERDUE: 'bg-rose-50 text-rose-700',
}

export default function FollowUpCenter() {
  const [tasks, setTasks] = useState<FollowUpTask[]>([])
  const [status, setStatus] = useState('')
  const [priority, setPriority] = useState('')
  const [sort, setSort] = useState('due_date:asc')
  const [loading, setLoading] = useState(true)
  const [updating, setUpdating] = useState<number | null>(null)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const [sortBy, sortOrder] = sort.split(':')
      setTasks(await api.followUps(status, priority, sortBy, sortOrder))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '跟进任务加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [status, priority, sort])

  const changeStatus = async (task: FollowUpTask, nextStatus: FollowUpStatus) => {
    setUpdating(task.id)
    setError('')
    try {
      await api.updateFollowUp(task.id, { status: nextStatus })
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '任务更新失败')
    } finally {
      setUpdating(null)
    }
  }

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>

          <h1 className="page-title mt-1">跟进中心</h1>
          <p className="page-subtitle">按优先级和截止时间管理客户跟进任务。</p>
        </div>
        <button className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-600" onClick={load}>
          <RefreshCw size={16} />刷新
        </button>
      </div>

      <div className="card grid gap-3 p-4 md:grid-cols-3">
        <select value={status} onChange={(event) => setStatus(event.target.value)} className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm">
          <option value="">全部状态</option>
          <option value="PENDING">待处理</option>
          <option value="OVERDUE">已逾期</option>
          <option value="COMPLETED">已完成</option>
        </select>
        <select value={priority} onChange={(event) => setPriority(event.target.value)} className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm">
          <option value="">全部优先级</option>
          <option value="HIGH">高优先级</option>
          <option value="MEDIUM">中优先级</option>
          <option value="LOW">低优先级</option>
        </select>
        <select value={sort} onChange={(event) => setSort(event.target.value)} className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm">
          <option value="due_date:asc">截止日期：由近到远</option>
          <option value="due_date:desc">截止日期：由远到近</option>
          <option value="priority:asc">优先级：由高到低</option>
          <option value="created_at:desc">创建时间：最新优先</option>
        </select>
      </div>

      {error && <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}

      <div className="card overflow-hidden">
        <div className="hidden grid-cols-[1fr_1.25fr_1.2fr_0.65fr_0.85fr_0.75fr_150px] gap-4 border-b border-slate-100 bg-slate-50 px-5 py-3 text-xs font-semibold uppercase tracking-wider text-slate-400 lg:grid">
          <span>客户</span><span>询盘</span><span>任务</span><span>优先级</span><span>截止日期</span><span>状态</span><span>操作</span>
        </div>
        {loading ? (
          <div className="grid min-h-64 place-items-center text-slate-400"><Loader2 className="animate-spin" /></div>
        ) : tasks.length === 0 ? (
          <div className="grid min-h-64 place-items-center text-center">
            <div><CalendarClock className="mx-auto text-slate-200" size={48} /><p className="mt-3 text-sm text-slate-400">没有符合条件的跟进任务</p></div>
          </div>
        ) : tasks.map((task) => (
          <div key={task.id} className="grid gap-3 border-b border-slate-100 px-5 py-4 last:border-0 lg:grid-cols-[1fr_1.25fr_1.2fr_0.65fr_0.85fr_0.75fr_150px] lg:items-center lg:gap-4">
            <div>
              <p className="text-sm font-semibold text-slate-800">{task.customer.company_name || '未关联客户'}</p>
              <p className="mt-1 text-xs text-slate-400">{task.customer.contact_name || task.customer.country || '信息待完善'}</p>
              <p className="mt-1 text-[11px] font-medium text-brand-600">
                负责人：{task.owner?.display_name || '未分配'}
              </p>
            </div>
            <Link to={`/inquiries/${task.inquiry_id}`} className="line-clamp-2 text-sm text-brand-600 hover:underline">{task.inquiry_content}</Link>
            <div><p className="text-sm font-medium text-slate-700">{task.title}</p><p className="mt-1 line-clamp-1 text-xs text-slate-400">{task.description}</p></div>
            <div><span className={`rounded-full px-2.5 py-1 text-xs font-medium ${priorityStyle[task.priority]}`}>{{HIGH:'高',MEDIUM:'中',LOW:'低'}[task.priority]}</span></div>
            <p className={`text-xs ${task.status === 'OVERDUE' ? 'font-semibold text-rose-600' : 'text-slate-500'}`}>{moment(task.due_date).toLocaleString('zh-CN')}</p>
            <div><span className={`rounded-full px-2.5 py-1 text-xs font-medium ${statusStyle[task.status]}`}>{{PENDING:'待处理',OVERDUE:'已逾期',COMPLETED:'已完成'}[task.status]}</span></div>
            <div className="flex items-center gap-2">
              {task.status !== 'COMPLETED' && (
                <button
                  onClick={() => changeStatus(task, 'COMPLETED')}
                  disabled={updating === task.id}
                  className="flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-2 text-xs font-medium text-emerald-700"
                >
                  {updating === task.id ? <Loader2 className="animate-spin" size={14} /> : <Check size={14} />}完成
                </button>
              )}
              <select
                value={task.status}
                onChange={(event) => changeStatus(task, event.target.value as FollowUpStatus)}
                disabled={updating === task.id}
                aria-label="修改任务状态"
                className="max-w-20 rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs"
              >
                <option value="PENDING">待处理</option>
                <option value="OVERDUE">逾期</option>
                <option value="COMPLETED">完成</option>
              </select>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
