import {
  AlertTriangle,
  Clock3,
  Inbox,
  KeyRound,
  ListTodo,
  Loader2,
  RefreshCw,
  ShieldCheck,
  UserPlus,
  Users,
  X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { api } from '../api'
import { PermissionGate, useAuth } from '../auth/AuthContext'
import type { User, UserRole, UserStatus } from '../types'

const roleLabels: Record<UserRole, string> = {
  ADMIN: '管理员',
  SALES_MANAGER: '销售经理',
  SALES: '销售人员',
}

const statusLabels: Record<UserStatus, string> = {
  ACTIVE: '启用',
  DISABLED: '停用',
}

const emptyForm = {
  username: '',
  display_name: '',
  email: '',
  password: '',
  role: 'SALES' as UserRole,
}

export default function UserManagement() {
  const { user: currentUser, hasPermission } = useAuth()
  const canManage = hasPermission('USER_MANAGE')
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [updatingId, setUpdatingId] = useState<number | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState(emptyForm)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      setUsers(await api.users())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '用户列表加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const createUser = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canManage || form.password.length < 8) return

    setCreating(true)
    setError('')
    setMessage('')
    try {
      const created = await api.createUser({
        username: form.username.trim(),
        display_name: form.display_name.trim(),
        email: form.email.trim(),
        password: form.password,
        role: form.role,
      })
      setUsers((current) => [...current, created])
      setForm(emptyForm)
      setShowCreate(false)
      setMessage(`已创建用户“${created.display_name}”，密码仅用于安全哈希，不会在页面保存。`)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '用户创建失败')
    } finally {
      setCreating(false)
    }
  }

  const updateUser = async (
    target: User,
    payload: Partial<Pick<User, 'role' | 'status'>>,
  ) => {
    if (!canManage || target.id === currentUser?.id) return

    setUpdatingId(target.id)
    setError('')
    setMessage('')
    try {
      const updated = await api.updateUser(target.id, payload)
      setUsers((current) => current.map((item) => (
        item.id === updated.id ? updated : item
      )))
      setMessage(`已更新“${updated.display_name}”的账号权限。`)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '用户更新失败')
    } finally {
      setUpdatingId(null)
    }
  }

  const activeUsers = users.filter((item) => item.status === 'ACTIVE').length
  const assignedInquiries = users.reduce((sum, item) => sum + item.assigned_inquiries, 0)
  const assignedTasks = users.reduce((sum, item) => sum + item.assigned_tasks, 0)
  const slaOverdue = users.reduce((sum, item) => sum + item.sla_overdue, 0)

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-brand-600">IDENTITY & ACCESS</p>
          <h1 className="page-title mt-1">用户管理</h1>
          <p className="page-subtitle">
            {canManage
              ? '创建企业账号、维护角色和启用状态。'
              : '查看销售团队成员及当前工作负载。账号变更仅限管理员。'}
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-600 transition hover:border-brand-300 hover:text-brand-700 disabled:opacity-60"
          >
            <RefreshCw className={loading ? 'animate-spin' : ''} size={16} />
            刷新
          </button>
          <PermissionGate permission="USER_MANAGE">
            <button
              type="button"
              className="btn-primary"
              onClick={() => {
                setForm(emptyForm)
                setShowCreate(true)
              }}
            >
              <UserPlus size={18} />
              新建用户
            </button>
          </PermissionGate>
        </div>
      </div>

      {currentUser && (
        <div className="flex items-center gap-3 rounded-xl border border-brand-100 bg-brand-50 px-4 py-3 text-sm text-brand-800">
          <ShieldCheck size={18} />
          当前登录：{currentUser.display_name} · {roleLabels[currentUser.role]}
        </div>
      )}

      {error && (
        <p role="alert" className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>
      )}
      {message && (
        <p className="rounded-xl bg-emerald-50 p-4 text-sm text-emerald-700">{message}</p>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric icon={<Users size={20} />} label="启用用户" value={activeUsers} note={`共 ${users.length} 个账号`} />
        <Metric icon={<Inbox size={20} />} label="负责询盘" value={assignedInquiries} note="团队当前负载" />
        <Metric icon={<ListTodo size={20} />} label="待办任务" value={assignedTasks} note="团队待处理任务" />
        <Metric icon={<AlertTriangle size={20} />} label="SLA 逾期" value={slaOverdue} note="需要及时响应" alert />
      </div>

      <div className="card overflow-hidden">
        <div className="hidden grid-cols-[1.3fr_1fr_1fr_0.8fr_0.8fr_0.8fr_1fr] gap-4 border-b border-slate-100 bg-slate-50 px-6 py-3 text-xs font-semibold uppercase tracking-wider text-slate-400 lg:grid">
          <span>用户</span>
          <span>角色</span>
          <span>状态</span>
          <span>询盘</span>
          <span>任务</span>
          <span>SLA</span>
          <span>最近登录</span>
        </div>

        {loading ? (
          <div className="grid min-h-52 place-items-center text-slate-400">
            <Loader2 className="animate-spin" size={26} />
          </div>
        ) : users.length === 0 ? (
          <div className="grid min-h-52 place-items-center text-sm text-slate-400">
            暂无可显示用户
          </div>
        ) : users.map((item) => {
          const busy = updatingId === item.id
          const isCurrent = currentUser?.id === item.id
          return (
            <div
              key={item.id}
              className="grid gap-4 border-b border-slate-100 px-5 py-5 last:border-0 lg:grid-cols-[1.3fr_1fr_1fr_0.8fr_0.8fr_0.8fr_1fr] lg:items-center lg:px-6"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <p className="truncate font-semibold text-slate-800">{item.display_name}</p>
                  {isCurrent && (
                    <span className="rounded-full bg-brand-50 px-2 py-0.5 text-[10px] font-semibold text-brand-700">
                      当前账号
                    </span>
                  )}
                </div>
                <p className="mt-1 truncate text-xs text-slate-400">
                  @{item.username} · {item.email}
                </p>
              </div>

              {canManage ? (
                <select
                  value={item.role}
                  disabled={busy || isCurrent}
                  onChange={(event) => void updateUser(item, {
                    role: event.target.value as UserRole,
                  })}
                  className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none disabled:bg-slate-50 disabled:text-slate-400"
                  aria-label={`修改${item.display_name}的角色`}
                >
                  {(Object.keys(roleLabels) as UserRole[]).map((role) => (
                    <option key={role} value={role}>{roleLabels[role]}</option>
                  ))}
                </select>
              ) : (
                <p className="text-sm text-slate-600">{roleLabels[item.role]}</p>
              )}

              {canManage ? (
                <select
                  value={item.status}
                  disabled={busy || isCurrent}
                  onChange={(event) => void updateUser(item, {
                    status: event.target.value as UserStatus,
                  })}
                  className={`rounded-lg border px-3 py-2 text-sm outline-none disabled:opacity-60 ${
                    item.status === 'ACTIVE'
                      ? 'border-emerald-100 bg-emerald-50 text-emerald-700'
                      : 'border-slate-200 bg-slate-100 text-slate-500'
                  }`}
                  aria-label={`修改${item.display_name}的状态`}
                >
                  {(Object.keys(statusLabels) as UserStatus[]).map((status) => (
                    <option key={status} value={status}>{statusLabels[status]}</option>
                  ))}
                </select>
              ) : (
                <span className={`w-fit rounded-full px-2.5 py-1 text-xs font-medium ${
                  item.status === 'ACTIVE'
                    ? 'bg-emerald-50 text-emerald-700'
                    : 'bg-slate-100 text-slate-500'
                }`}>
                  {statusLabels[item.status]}
                </span>
              )}

              <Load label="负责询盘" value={item.assigned_inquiries} />
              <Load label="待办任务" value={item.assigned_tasks} />
              <Load label="SLA逾期" value={item.sla_overdue} alert={item.sla_overdue > 0} />
              <p className="text-xs text-slate-500">
                {item.last_login_at ? formatDate(item.last_login_at) : '尚未登录'}
                {busy && <Loader2 className="ml-2 inline animate-spin" size={13} />}
              </p>
            </div>
          )
        })}
      </div>

      {showCreate && canManage && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4">
          <form onSubmit={createUser} className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-800">创建企业用户</h2>
                <p className="mt-1 text-sm text-slate-500">
                  密码由后端安全哈希，前端不会保存或回显。
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="text-slate-400 hover:text-slate-600"
                aria-label="关闭创建用户窗口"
              >
                <X size={20} />
              </button>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <Field label="用户名">
                <input
                  autoFocus
                  required
                  value={form.username}
                  onChange={(event) => setForm((current) => ({
                    ...current,
                    username: event.target.value,
                  }))}
                  className="form-input"
                  placeholder="例如：zhangsan"
                />
              </Field>
              <Field label="显示名称">
                <input
                  required
                  value={form.display_name}
                  onChange={(event) => setForm((current) => ({
                    ...current,
                    display_name: event.target.value,
                  }))}
                  className="form-input"
                  placeholder="例如：张三"
                />
              </Field>
              <div className="sm:col-span-2">
                <Field label="企业邮箱">
                  <input
                    required
                    type="email"
                    value={form.email}
                    onChange={(event) => setForm((current) => ({
                      ...current,
                      email: event.target.value,
                    }))}
                    className="form-input"
                    placeholder="name@example.com"
                  />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Field label="初始密码">
                  <div className="relative">
                    <KeyRound className="absolute left-3 top-3 text-slate-400" size={17} />
                    <input
                      required
                      type="password"
                      minLength={8}
                      autoComplete="new-password"
                      value={form.password}
                      onChange={(event) => setForm((current) => ({
                        ...current,
                        password: event.target.value,
                      }))}
                      className="form-input pl-10"
                      placeholder="至少 8 个字符"
                    />
                  </div>
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Field label="角色">
                  <select
                    value={form.role}
                    onChange={(event) => setForm((current) => ({
                      ...current,
                      role: event.target.value as UserRole,
                    }))}
                    className="form-input bg-white"
                  >
                    {(Object.keys(roleLabels) as UserRole[]).map((role) => (
                      <option key={role} value={role}>{roleLabels[role]}</option>
                    ))}
                  </select>
                </Field>
              </div>
            </div>

            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-xl px-4 py-2.5 text-sm text-slate-600 hover:bg-slate-50"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={
                  creating
                  || !form.username.trim()
                  || !form.display_name.trim()
                  || !form.email.trim()
                  || form.password.length < 8
                }
                className="btn-primary"
              >
                {creating && <Loader2 className="animate-spin" size={17} />}
                创建用户
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  )
}

function Metric({
  icon,
  label,
  value,
  note,
  alert = false,
}: {
  icon: ReactNode
  label: string
  value: number
  note: string
  alert?: boolean
}) {
  return (
    <article className="card flex items-center gap-4 p-5">
      <span className={`grid h-11 w-11 place-items-center rounded-xl ${
        alert ? 'bg-rose-50 text-rose-700' : 'bg-brand-50 text-brand-700'
      }`}>
        {alert ? <Clock3 size={20} /> : icon}
      </span>
      <div>
        <p className="text-2xl font-bold text-slate-800">{value}</p>
        <p className="text-sm font-medium text-slate-600">{label}</p>
        <p className="mt-0.5 text-xs text-slate-400">{note}</p>
      </div>
    </article>
  )
}

function Load({ label, value, alert = false }: { label: string; value: number; alert?: boolean }) {
  return (
    <p className={`text-sm font-semibold ${alert ? 'text-rose-600' : 'text-slate-700'}`}>
      <span className="mr-2 text-xs font-normal text-slate-400 lg:hidden">{label}</span>
      {value}
    </p>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-2 block text-sm font-medium text-slate-600">{label}</span>
      {children}
    </label>
  )
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}
