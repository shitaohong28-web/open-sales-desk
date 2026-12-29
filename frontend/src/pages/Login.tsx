import {
  Building2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  LockKeyhole,
  Mail,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth/AuthContext'

interface LoginForm {
  username: string
  password: string
  display_name: string
  email: string
}

const emptyForm: LoginForm = {
  username: '',
  password: '',
  display_name: '',
  email: '',
}

/** 与工作台侧栏一致的Open Sales Desk几何印记 */
function BrandMark({ size = 38 }: { size?: number }) {
  return (
    <svg className="brand-mark" viewBox="0 0 36 36" width={size} height={size} fill="none" aria-hidden="true">
      <rect width="36" height="36" rx="9" fill="#174d46" />
      <rect x="0.75" y="0.75" width="34.5" height="34.5" rx="8.25" stroke="#4dd4ac" strokeOpacity="0.32" strokeWidth="1.5" />
      <path d="M8.5 23.5L15 12.5L19.6 19.8L22.8 15.2L27.5 23.5" stroke="#5be0b9" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M9 26.8C13.8 25.1 21.8 25.1 27 26.8" stroke="#c8f4e7" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}

export default function Login() {
  const navigate = useNavigate()
  const location = useLocation()
  const { state, login, bootstrap } = useAuth()
  const [initialized, setInitialized] = useState<boolean | null>(null)
  const [checking, setChecking] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [form, setForm] = useState(emptyForm)
  const [brand,setBrand]=useState('Open Sales Desk')
  const [workspaceName,setWorkspaceName]=useState('')
  const [custom,setCustom]=useState(false)
  const [protectedSetup,setProtectedSetup]=useState(false)
  const [hasLaunchCode]=useState(()=>window.location.hash.startsWith('#setup=')&&window.location.hash.length>38)
  const [setupCode,setSetupCode]=useState(()=>new URLSearchParams(window.location.hash.slice(1)).get('setup')||'')
  useEffect(()=>{
    if(window.location.hash.startsWith('#setup='))window.history.replaceState(window.history.state,'',window.location.pathname+window.location.search)
  },[])
  const [error, setError] = useState('')

  const checkStatus = async () => {
    setChecking(true)
    setError('')
    try {
      const result = await api.authStatus()
      setBrand(result.workspace_name || 'Open Sales Desk')
      setCustom(!result.workspace_locked)
      setProtectedSetup(result.setup_protected)
      document.title=(result.workspace_name||'Open Sales Desk')+' · 销售工作台'
      setInitialized(
        typeof result.initialized === 'boolean'
          ? result.initialized
          : !Boolean(result.bootstrap_required),
      )
    } catch (caught) {
      setInitialized(null)
      setError(caught instanceof Error ? caught.message : '认证服务状态检查失败')
    } finally {
      setChecking(false)
    }
  }

  useEffect(() => {
    if (state === 'anonymous') void checkStatus()
  }, [state])

  if (state === 'authenticated') {
    return <Navigate to={requestedPath(location.state)} replace />
  }

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (initialized === null) return

    setSubmitting(true)
    setError('')
    try {
      if (initialized) {
        await login(form.username.trim(), form.password)
      } else {
        await bootstrap({
          setup_code: setupCode,
          workspace_name: custom?workspaceName.trim():undefined,
          username: form.username.trim(),
          password: form.password,
          display_name: form.display_name.trim(),
          email: form.email.trim(),
        })
      }
      navigate(requestedPath(location.state), { replace: true })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '登录失败')
    } finally {
      setSubmitting(false)
    }
  }

  const settingUp = initialized === false

  return (
    <main className="auth-shell">
      <section className="auth-brand" aria-label="系统概览">
        <div className="auth-grid-bg" aria-hidden="true" />

        <div className="auth-brand-top">
          <BrandMark size={40} />
          <div>
            <p className="auth-brand-name">{brand} · 销售与营销</p>
            <p className="auth-brand-sub">销售与客户管理</p>
          </div>
        </div>

        <div className="auth-brand-copy">
          <span className="auth-kicker">销售工作台</span>
          <h1 className="auth-headline">
            把每条询盘跟进到底。
          </h1>
          <p className="auth-lead">
            把官网和邮箱来信放在一起，查看产品资料，安排下一次联系。
          </p>

          <div className="auth-features">
            <Feature
              icon={<ShieldCheck size={18} />}
              title="登录与权限"
              note="按管理员、销售经理与销售角色隔离业务视图"
            />
            <Feature
              icon={<Building2 size={18} />}
              title="团队协同"
              note="询盘分配、跟进时限提醒与回复草稿审批"
            />
            <Feature
              icon={<KeyRound size={18} />}
              title="知识引用"
              note="检索可用文档，核对回复所用的原始资料"
            />
          </div>
        </div>

        <p className="auth-brand-foot">外部模型和邮件状态请在登录后查看。</p>
      </section>

      <section className="auth-main">
        <div className="auth-container">
          <div className="auth-mobile-brand">
            <BrandMark size={36} />
            <div>
              <p className="auth-brand-name" style={{ color: 'var(--ink)' }}>
                {brand} · 销售与营销
              </p>
              <p className="auth-brand-sub" style={{ color: 'var(--muted)' }}>
                销售与客户管理
              </p>
            </div>
          </div>

          <div className="auth-card">
            {checking || state === 'loading' ? (
              <div className="auth-state">
                <div>
                  <Loader2 className="mx-auto animate-spin" style={{ color: 'var(--green)' }} size={28} />
                  <p>正在检查登录与权限状态…</p>
                </div>
              </div>
            ) : initialized === null ? (
              <div className="auth-state">
                <div>
                  <LockKeyhole className="mx-auto" style={{ color: 'var(--red)' }} size={32} />
                  <h1>认证服务暂不可用</h1>
                  <p>{error}</p>
                  <button type="button" onClick={() => void checkStatus()} className="btn-primary" style={{ marginTop: 18 }}>
                    重新检查
                  </button>
                </div>
              </div>
            ) : (
              <>
                <p className="auth-eyebrow">{settingUp ? '首次使用' : '账号登录'}</p>
                <h1 className="auth-title">{settingUp ? '创建管理员账号' : '登录销售工作台'}</h1>
                <p className="auth-desc">
                  {settingUp
                    ? '填写你自己的信息，密码只由本地工作台验证。'
                    : '使用企业内部账号继续访问业务数据。'}
                </p>

                <form onSubmit={submit} className="auth-form">
                  {settingUp && (
                    <>
                      {custom&&<InputField icon={<UserRound size={16}/>} label="工作区名称">
                        <input required maxLength={60} value={workspaceName} onChange={e=>setWorkspaceName(e.target.value)} placeholder="公司、店铺或团队名称" autoComplete="organization"/>
                      </InputField>}
                      {protectedSetup&&!hasLaunchCode&&<InputField icon={<UserRound size={16}/>} label="本机初始化码">
                        <input required type="password" autoComplete="off" value={setupCode} onChange={e=>setSetupCode(e.target.value.trim())} placeholder="见数据目录 first-setup.txt"/>
                      </InputField>}
                      <InputField icon={<UserRound size={16} />} label="显示名称">
                        <input
                          required
                          autoComplete="name"
                          value={form.display_name}
                          onChange={(event) =>
                            setForm((current) => ({
                              ...current,
                              display_name: event.target.value,
                            }))
                          }
                          placeholder="你的姓名或称呼"
                        />
                      </InputField>
                      <InputField icon={<Mail size={16} />} label="工作邮箱">
                        <input
                          required
                          type="email"
                          autoComplete="email"
                          value={form.email}
                          onChange={(event) =>
                            setForm((current) => ({
                              ...current,
                              email: event.target.value,
                            }))
                          }
                          placeholder="admin@example.test"
                        />
                      </InputField>
                    </>
                  )}

                  <InputField icon={<UserRound size={16} />} label="用户名">
                    <input
                      required
                      autoFocus={!settingUp}
                      autoComplete="username"
                      value={form.username}
                      onChange={(event) =>
                        setForm((current) => ({
                          ...current,
                          username: event.target.value,
                        }))
                      }
                      placeholder="请输入用户名"
                    />
                  </InputField>

                  <InputField
                    icon={<LockKeyhole size={16} />}
                    label="密码"
                    trailing={
                      <button
                        type="button"
                        className="auth-pw-toggle"
                        aria-label={showPassword ? '隐藏密码' : '显示密码'}
                        title={showPassword ? '隐藏密码' : '显示密码'}
                        onClick={() => setShowPassword((visible) => !visible)}
                      >
                        {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    }
                  >
                    <input
                      required
                      type={showPassword ? 'text' : 'password'}
                      minLength={8}
                      autoComplete={settingUp ? 'new-password' : 'current-password'}
                      value={form.password}
                      onChange={(event) =>
                        setForm((current) => ({
                          ...current,
                          password: event.target.value,
                        }))
                      }
                      placeholder="至少 8 个字符"
                    />
                  </InputField>

                  {error && (
                    <p role="alert" className="problem">
                      {error}
                    </p>
                  )}

                  <button
                    type="submit"
                    disabled={
                      submitting ||
                      !form.username.trim() ||
                      form.password.length < 8 ||
                      (settingUp && (!form.display_name.trim() || !form.email.trim()))
                    }
                    className="btn-primary auth-submit"
                  >
                    {submitting && <Loader2 className="animate-spin" size={17} />}
                    {settingUp ? '创建管理员并进入系统' : '安全登录'}
                  </button>
                </form>
              </>
            )}
          </div>
        </div>
      </section>
    </main>
  )
}

function InputField({
  icon,
  label,
  trailing,
  children,
}: {
  icon: ReactNode
  label: string
  trailing?: ReactNode
  children: ReactNode
}) {
  return (
    <label className="auth-field">
      <span className="auth-field-label">{label}</span>
      <span className="auth-input-wrap">
        {icon}
        {children}
        {trailing}
      </span>
    </label>
  )
}

function Feature({
  icon,
  title,
  note,
}: {
  icon: ReactNode
  title: string
  note: string
}) {
  return (
    <div className="auth-feature">
      <span className="auth-feature-icon" aria-hidden="true">
        {icon}
      </span>
      <div>
        <strong>{title}</strong>
        <p>{note}</p>
      </div>
    </div>
  )
}

function requestedPath(state: unknown): string {
  if (!state || typeof state !== 'object' || !('from' in state)) return '/dashboard'
  const from = (state as { from?: { pathname?: unknown; search?: unknown } }).from
  if (!from || typeof from.pathname !== 'string' || !from.pathname.startsWith('/')) {
    return '/dashboard'
  }
  const search = typeof from.search === 'string' ? from.search : ''
  return `${from.pathname}${search}`
}
