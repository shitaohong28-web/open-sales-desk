import { type ReactNode, useCallback, useEffect, useState } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import {
  Activity,
  BookOpen,
  Boxes,
  CalendarCheck,
  ChartNoAxesCombined,
  ChevronDown,
  ClipboardList,
  Database,
  FileCheck2,
  FilePenLine,
  Inbox,
  LayoutDashboard,
  LogOut,
  Mail,
  Menu,
  MonitorCog,
  PackageSearch,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ScanSearch,
  Search,
  ShieldCheck,
  Sparkles,
  Users,
  UsersRound,
  X,
  type LucideIcon,
} from 'lucide-react'
import { type AppPermission, useAuth } from '../auth/AuthContext'
import { request } from '../api'
import { Finder } from './Search'
import { type Mode, desk } from './service'

type Entry = { label: string; url: string; icon: LucideIcon; permission?: AppPermission }

const sections: { title: string; links: Entry[] }[] = [
  {
    title: '日常工作',
    links: [
      { label: '工作台', url: '/dashboard', icon: LayoutDashboard },
      { label: '询盘收件箱', url: '/inquiries', icon: Inbox },
      { label: '客户', url: '/customers', icon: Users },
      { label: '跟进任务', url: '/follow-ups', icon: CalendarCheck },
      { label: '渠道接入', url: '/email-integration', icon: Mail, permission: 'TEAM_VIEW' },
    ],
  },
  {
    title: '产品与营销',
    links: [
      { label: '产品目录', url: '/products', icon: Boxes },
      { label: '营销工作室', url: '/marketing', icon: FilePenLine },
      { label: '知识中心', url: '/knowledge', icon: BookOpen },
      { label: '回复审批', url: '/approvals', icon: FileCheck2, permission: 'REPLY_APPROVE' },
    ],
  },
  {
    title: '更多工具',
    links: [
      { label: '我的工作', url: '/my-work', icon: ClipboardList },
      { label: '快速分析', url: '/analysis', icon: ScanSearch },
      { label: '回复助手', url: '/reply', icon: Sparkles },
      { label: '产品洞察', url: '/product-intelligence', icon: ChartNoAxesCombined },
      { label: '产品资料', url: '/product-knowledge', icon: PackageSearch },
      { label: '本地文档', url: '/documents', icon: Database, permission: 'KNOWLEDGE_MANAGE' },
    ],
  },
  {
    title: '系统管理',
    links: [
      { label: '团队账号', url: '/users', icon: UsersRound, permission: 'USER_VIEW' },
      { label: 'AI 与用量', url: '/ai-usage', icon: Activity, permission: 'SYSTEM_CONFIG' },
      { label: '操作记录', url: '/audit-logs', icon: ShieldCheck, permission: 'AUDIT_VIEW' },
    ],
  },
]

function modeText(mode: Mode) {
  if (mode.ai === 'external') return '外部模型已启用'
  if (mode.ai === 'blocked') return '外部 AI 停用'
  return mode.demo ? '本地演示' : '本地模式'
}

function modeClass(mode: Mode) {
  if (mode.ai === 'external') return 'mode live-mode'
  if (mode.ai === 'blocked') return 'mode blocked-mode'
  return 'mode'
}

function modeTitle(mode: Mode) {
  return mode.demo?'演示数据 · 禁止真实收信':(mode.ai==='external'?mode.model+' · ':'')+'邮箱状态见渠道接入'
}

/** 工作台标识 */
function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 36 36" width="32" height="32" fill="none" aria-hidden="true">
      <rect width="36" height="36" rx="9" fill="#174d46" />
      <rect x="0.75" y="0.75" width="34.5" height="34.5" rx="8.25" stroke="#4dd4ac" strokeOpacity="0.32" strokeWidth="1.5" />
      <path d="M8.5 23.5L15 12.5L19.6 19.8L22.8 15.2L27.5 23.5" stroke="#5be0b9" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M9 26.8C13.8 25.1 21.8 25.1 27 26.8" stroke="#c8f4e7" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}

export function Shell({ children }: { children: ReactNode }) {
  const { user, hasPermission, logout } = useAuth()
  const { pathname, search } = useLocation()
  const [workspaceName,setName]=useState('Open Sales Desk')
  const [editable,setEditable]=useState(false)
  useEffect(()=>{
    const c=new AbortController()
    request<{name:string;editable:boolean}>('/workspace/profile',{signal:c.signal}).then(v=>{
      setName(v.name);setEditable(v.editable);document.title=v.name+' · 销售工作台'
    }).catch(()=>{})
    return ()=>c.abort()
  },[])
  async function rename(){
    const value=window.prompt('修改工作区名称',workspaceName)?.trim()
    if(!value||value===workspaceName)return
    try{
      const next=await request<{name:string}>('/workspace/profile',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:value})})
      setName(next.name);document.title=next.name+' · 销售工作台'
    }catch(e){setError(e instanceof Error?e.message:'无法更新工作区名称')}
  }
  const [open, setOpen] = useState(false)
  const [compact, setCompact] = useState(false)
  const [finder, setFinder] = useState(false)
  const [mode, setMode] = useState<Mode>()
  const [error, setError] = useState('')
  const close = useCallback(() => setFinder(false), [])

  const menus = sections
    .map((group) => ({
      ...group,
      links: group.links.filter((item) => !item.permission || hasPermission(item.permission)),
    }))
    .filter((group) => group.links.length)

  const links = menus.flatMap((group) => group.links)
  const currentGroup = menus.find((group) =>
    group.links.some((item) => pathname === item.url || pathname.startsWith(item.url + '/')),
  )
  const current = links.find((item) => pathname === item.url || pathname.startsWith(item.url + '/'))

  useEffect(() => {
    setOpen(false)
    setFinder(false)
    window.scrollTo(0, 0)
  }, [pathname, search])

  useEffect(() => {
    let alive = true
    let version = 0
    function refreshMode() {
      const expected = ++version
      desk.mode().then(data => {
        if (alive && expected === version) setMode(data)
      }).catch(() => {})
    }
    refreshMode()
    window.addEventListener('desk-mode-changed', refreshMode)
    window.addEventListener('focus', refreshMode)
    function handle(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setFinder((visible) => !visible)
      }
      if (event.key === 'Escape') {
        setOpen(false)
        setFinder(false)
      }
    }
    window.addEventListener('keydown', handle)
    return () => {
      alive = false
      window.removeEventListener('desk-mode-changed', refreshMode)
      window.removeEventListener('focus', refreshMode)
      window.removeEventListener('keydown', handle)
    }
  }, [user?.id])

  if (!user) return null

  const role = { ADMIN: '管理员', SALES_MANAGER: '销售经理', SALES: '销售' }[user.role]
  const name = user.display_name || user.username
  const initial = name.slice(0, 1).toUpperCase()

  function sideLink(item: Entry) {
    const Icon = item.icon
    return (
      <NavLink
        className={({ isActive }) => 'rail-link' + (isActive ? ' selected' : '')}
        to={item.url}
        title={item.label}
        key={item.url}
        onClick={() => setOpen(false)}
      >
        <Icon size={17} />
        <span>{item.label}</span>
      </NavLink>
    )
  }

  return (
    <div className={'hub' + (open ? ' drawer-open' : '') + (compact ? ' narrow' : '')}>
      {open && <button className="scrim" onClick={() => setOpen(false)} aria-label="收起侧栏" />}

      <aside className="rail">
        <div className="masthead">
          <Link to="/dashboard" aria-label={workspaceName+'销售工作台'} className="logo-link">
            <BrandMark />
            <span>
              <strong title={workspaceName} style={{overflow:"hidden",textOverflow:"ellipsis",whiteSpace:"nowrap",display:"block",maxWidth:152}}>{workspaceName}</strong>
              <small>销售与营销</small>
            </span>
          </Link>
          {editable&&!compact&&<button className="rename-workspace" aria-label="修改工作区名称" title="修改工作区名称" onClick={rename}><FilePenLine size={15}/></button>}
          <button className="close-rail" onClick={() => setOpen(false)} aria-label="关闭菜单">
            <X size={17} />
          </button>
        </div>

        <nav aria-label="功能导航">
          {menus.map((group) =>
            group.title === '更多工具' ? (
              <details
                className="rail-more"
                key={group.title}
                open={group.links.some((item) => pathname === item.url || pathname.startsWith(item.url + '/'))}
              >
                <summary title="更多工具">
                  <MonitorCog size={17} />
                  <span>更多工具</span>
                  <ChevronDown size={15} className="more-chevron" aria-hidden="true" />
                </summary>
                {group.links.map(sideLink)}
              </details>
            ) : (
              <div className="rail-group" key={group.title}>
                <p>{group.title}</p>
                {group.links.map(sideLink)}
              </div>
            ),
          )}
        </nav>

        {mode && (
          <div className="rail-mode-mobile" title={modeTitle(mode)}>
            <span>运行模式</span>
            <span className={modeClass(mode)}>
              <span className="mode-dot" aria-hidden="true" />
              {modeText(mode)}
            </span>
          </div>
        )}

        <div className="rail-user" title={`${name} · ${role}`}>
          <i aria-hidden="true">{initial}</i>
          <div>
            <strong>{name}</strong>
            <small>{role}</small>
          </div>
          <button
            aria-label="退出登录"
            title="退出登录"
            onClick={() => logout().catch(() => setError('退出失败，请重试'))}
          >
            <LogOut size={15} />
          </button>
        </div>
      </aside>

      <div className="surface">
        <header className="topline">
          <button className="drawer-toggle iconbtn" aria-label="打开菜单" onClick={() => setOpen(true)}>
            <Menu size={19} />
          </button>
          <button
            className="desktop-toggle iconbtn"
            aria-label={compact ? '展开侧栏' : '折叠侧栏'}
            title={compact ? '展开侧栏' : '折叠侧栏'}
            onClick={() => setCompact(!compact)}
          >
            {compact ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>

          <div className="topline-crumb" aria-label="当前位置">
            {currentGroup && (
              <>
                <span className="topline-section">{currentGroup.title}</span>
                <span className="topline-sep" aria-hidden="true">/</span>
              </>
            )}
            <span className="topline-current">{current?.label || '销售工作台'}</span>
          </div>

          <button className="omni" aria-label="全局搜索" onClick={() => setFinder(true)}>
            <Search size={15} />
            <span>搜索客户、询盘、型号</span>
            <kbd>Ctrl K</kbd>
          </button>

          {mode && (
            <span className={modeClass(mode)} title={modeTitle(mode)}>
              <span className="mode-dot" aria-hidden="true" />
              {modeText(mode)}
            </span>
          )}

          <div className="topbar-user" title={`${name} · ${role}`}>
            <i className="topbar-avatar" aria-hidden="true">{initial}</i>
            <span className="topbar-name">{name}</span>
            <span className="topbar-role">{role}</span>
          </div>

          <Link className="action primary compact-create" to="/inquiries?new=1">
            <Plus size={15} />
            <span>新建询盘</span>
          </Link>
        </header>

        <div className="mobile-meta" aria-label="当前账号与运行模式">
          <span className="mobile-meta-user">
            <i className="topbar-avatar" aria-hidden="true">{initial}</i>
            <span className="topbar-name">{name}</span>
            <span className="topbar-role">{role}</span>
          </span>
          {mode && (
            <span className={modeClass(mode)} title={modeTitle(mode)}>
              <span className="mode-dot" aria-hidden="true" />
              {modeText(mode)}
            </span>
          )}
        </div>

        <main className="hub-body">
          {error && (
            <p role="alert" className="problem">
              {error}
            </p>
          )}
          {children}
        </main>
      </div>

      <nav className="mobilebar" aria-label="常用功能">
        {[links[0], links[1], ...links.filter((item) => ['/marketing', '/knowledge'].includes(item.url))]
          .filter(Boolean)
          .map(sideLink)}
        <button type="button" onClick={() => setOpen(true)}>
          <Menu size={17} />
          更多
        </button>
      </nav>

      {finder && <Finder close={close} links={links} />}
    </div>
  )
}
