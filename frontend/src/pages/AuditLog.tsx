import {
  CalendarRange,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Filter,
  Loader2,
  RefreshCw,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../api'
import { useAuth } from '../auth/AuthContext'
import type { AuditLog as AuditLogItem, User } from '../types'

interface Filters {
  userId: string
  action: string
  startDate: string
  endDate: string
}

const emptyFilters: Filters = {
  userId: '',
  action: '',
  startDate: '',
  endDate: '',
}

export default function AuditLog() {
  const { user: currentUser } = useAuth()
  const [logs, setLogs] = useState<AuditLogItem[]>([])
  const [users, setUsers] = useState<User[]>([])
  const [filters, setFilters] = useState(emptyFilters)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [expandedId, setExpandedId] = useState<number | null>(null)

  const load = async (nextFilters = filters) => {
    setLoading(true)
    setError('')
    try {
      const result = await api.auditLogs({
        userId: nextFilters.userId ? Number(nextFilters.userId) : undefined,
        action: nextFilters.action.trim() || undefined,
        startDate: nextFilters.startDate || undefined,
        endDate: nextFilters.endDate || undefined,
      })
      setLogs(result)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '操作审计记录加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void Promise.all([
      load(emptyFilters),
      api.users().then(setUsers).catch(() => setUsers([])),
    ])
  }, [])

  const actions = useMemo(
    () => [...new Set(logs.map((item) => item.action))].sort(),
    [logs],
  )

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void load()
  }

  const reset = () => {
    setFilters(emptyFilters)
    setExpandedId(null)
    void load(emptyFilters)
  }

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-brand-600">SECURITY AUDIT</p>
          <h1 className="page-title mt-1">操作审计</h1>
          <p className="page-subtitle">
            追踪登录、权限、询盘分配和关键业务数据变更。
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-600 transition hover:border-brand-300 hover:text-brand-700 disabled:opacity-60"
        >
          <RefreshCw className={loading ? 'animate-spin' : ''} size={16} />
          刷新
        </button>
      </div>

      {currentUser && (
        <div className="flex items-center gap-3 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-800">
          <ShieldCheck size={18} />
          审计查看人：{currentUser.display_name} · 管理员
        </div>
      )}

      <form onSubmit={submit} className="card p-4 md:p-5">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-[1fr_1fr_1fr_1fr_auto]">
          <label className="block">
            <span className="mb-1.5 block text-xs font-medium text-slate-500">操作用户</span>
            <select
              value={filters.userId}
              onChange={(event) => setFilters((current) => ({
                ...current,
                userId: event.target.value,
              }))}
              className="form-input bg-white"
            >
              <option value="">全部用户</option>
              {users.map((user) => (
                <option key={user.id} value={user.id}>{user.display_name}</option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="mb-1.5 block text-xs font-medium text-slate-500">操作类型</span>
            <input
              list="audit-action-options"
              value={filters.action}
              onChange={(event) => setFilters((current) => ({
                ...current,
                action: event.target.value,
              }))}
              className="form-input"
              placeholder="例如 LOGIN"
            />
            <datalist id="audit-action-options">
              {actions.map((action) => <option key={action} value={action} />)}
            </datalist>
          </label>

          <label className="block">
            <span className="mb-1.5 block text-xs font-medium text-slate-500">开始日期</span>
            <input
              type="date"
              value={filters.startDate}
              onChange={(event) => setFilters((current) => ({
                ...current,
                startDate: event.target.value,
              }))}
              className="form-input"
            />
          </label>

          <label className="block">
            <span className="mb-1.5 block text-xs font-medium text-slate-500">结束日期</span>
            <input
              type="date"
              value={filters.endDate}
              min={filters.startDate || undefined}
              onChange={(event) => setFilters((current) => ({
                ...current,
                endDate: event.target.value,
              }))}
              className="form-input"
            />
          </label>

          <div className="flex items-end gap-2">
            <button type="submit" disabled={loading} className="btn-primary px-4">
              <Filter size={16} />
              筛选
            </button>
            <button
              type="button"
              onClick={reset}
              className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-500 hover:text-slate-700"
            >
              重置
            </button>
          </div>
        </div>
      </form>

      {error && (
        <p role="alert" className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        <Summary
          icon={<ClipboardList size={19} />}
          label="当前记录"
          value={logs.length}
          note="按当前筛选条件"
        />
        <Summary
          icon={<UserRound size={19} />}
          label="涉及用户"
          value={new Set(logs.map((item) => item.user_id).filter(Boolean)).size}
          note="执行关键操作的账号"
        />
        <Summary
          icon={<CalendarRange size={19} />}
          label="操作类型"
          value={new Set(logs.map((item) => item.action)).size}
          note="可审计行为种类"
        />
      </div>

      <div className="card overflow-hidden">
        <div className="hidden grid-cols-[170px_1fr_1fr_1fr_44px] gap-4 border-b border-slate-100 bg-slate-50 px-6 py-3 text-xs font-semibold uppercase tracking-wider text-slate-400 md:grid">
          <span>时间</span>
          <span>用户</span>
          <span>操作</span>
          <span>资源</span>
          <span />
        </div>

        {loading ? (
          <div className="grid min-h-64 place-items-center text-slate-400">
            <Loader2 className="animate-spin" size={28} />
          </div>
        ) : logs.length === 0 ? (
          <div className="grid min-h-64 place-items-center text-center text-sm text-slate-400">
            <div>
              <ClipboardList className="mx-auto mb-3" size={34} />
              当前筛选条件下暂无审计记录
            </div>
          </div>
        ) : logs.map((log) => {
          const open = expandedId === log.id
          const actor = log.user?.display_name
            || users.find((item) => item.id === log.user_id)?.display_name
            || (log.user_id ? `用户 #${log.user_id}` : '系统')
          return (
            <article key={log.id} className="border-b border-slate-100 last:border-0">
              <button
                type="button"
                onClick={() => setExpandedId(open ? null : log.id)}
                className="grid w-full gap-3 px-5 py-4 text-left transition hover:bg-slate-50 md:grid-cols-[170px_1fr_1fr_1fr_44px] md:items-center md:gap-4 md:px-6"
              >
                <p className="text-xs text-slate-500">{formatTime(log.created_at)}</p>
                <p className="text-sm font-medium text-slate-700">{actor}</p>
                <p>
                  <span className="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-semibold text-brand-700">
                    {log.action}
                  </span>
                </p>
                <p className="truncate text-sm text-slate-500">
                  {log.resource_type}
                  {log.resource_id !== null && log.resource_id !== undefined
                    ? ` #${log.resource_id}`
                    : ''}
                </p>
                <span className="text-slate-400">
                  {open ? <ChevronDown size={18} /> : <ChevronRight size={18} />}
                </span>
              </button>

              {open && (
                <div className="grid gap-4 border-t border-slate-100 bg-slate-50/70 px-5 py-5 md:grid-cols-2 md:px-6">
                  <AuditData title="变更前" value={log.before_data} />
                  <AuditData title="变更后" value={log.after_data} />
                </div>
              )}
            </article>
          )
        })}
      </div>
    </section>
  )
}

function Summary({
  icon,
  label,
  value,
  note,
}: {
  icon: React.ReactNode
  label: string
  value: number
  note: string
}) {
  return (
    <article className="card flex items-center gap-4 p-5">
      <span className="grid h-11 w-11 place-items-center rounded-xl bg-indigo-50 text-indigo-700">
        {icon}
      </span>
      <div>
        <p className="text-2xl font-bold text-slate-800">{value}</p>
        <p className="text-sm font-medium text-slate-600">{label}</p>
        <p className="mt-0.5 text-xs text-slate-400">{note}</p>
      </div>
    </article>
  )
}

function AuditData({ title, value }: { title: string; value: unknown }) {
  return (
    <div>
      <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{title}</p>
      <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all rounded-xl border border-slate-200 bg-white p-4 text-xs leading-5 text-slate-600">
        {formatAuditData(value)}
      </pre>
    </div>
  )
}

function formatAuditData(value: unknown): string {
  if (value === null || value === undefined || value === '') return '无'

  let parsed = value
  if (typeof value === 'string') {
    try {
      parsed = JSON.parse(value)
    } catch {
      parsed = value
    }
  }

  if (typeof parsed === 'string') return parsed
  try {
    return JSON.stringify(redactSecrets(parsed), null, 2)
  } catch {
    return String(parsed)
  }
}

function redactSecrets(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(redactSecrets)
  if (!value || typeof value !== 'object') return value

  return Object.fromEntries(
    Object.entries(value).map(([key, item]) => {
      const normalized = key.toLowerCase()
      if (
        normalized.includes('password')
        || normalized.includes('token')
        || normalized.includes('secret')
        || normalized.includes('hash')
      ) {
        return [key, '[REDACTED]']
      }
      return [key, redactSecrets(item)]
    }),
  )
}

function formatTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}
