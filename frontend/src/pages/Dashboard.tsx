import {
  ArrowRight,
  Boxes,
  Mail,
  ArrowUpRight,
  BookOpen,
  CalendarCheck,
  CheckCheck,
  CircleCheckBig,
  Clock,
  FileCheck2,
  FilePenLine,
  Inbox,
  RefreshCw,
  UsersRound,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { desk, prettyError, phase, type Desk, type Overview } from '../workspace/service'
import { useAuth } from '../auth/AuthContext'

const stageKeys = Object.keys(phase)

const priorityMap: Record<string, { label: string; tone: string }> = {
  URGENT: { label: '紧急', tone: 'red' },
  HIGH: { label: '高优先', tone: 'amber' },
  MEDIUM: { label: '普通', tone: '' },
  LOW: { label: '低', tone: '' },
}

function due(value: string) {
  const ts = Date.parse(value)
  if (Number.isNaN(ts)) return null
  const mins = Math.ceil((ts - Date.now()) / 60000)
  const amount = Math.abs(mins)
  const span =
    amount < 60
      ? `${amount} 分钟`
      : amount < 1440
        ? `${Math.ceil(amount / 60)} 小时`
        : `${Math.ceil(amount / 1440)} 天`
  const title = new Date(ts).toLocaleString('zh-CN')
  if (mins <= 0) {
    return (
      <span className="due-pill is-overdue" title={title}>
        <Clock size={12} aria-hidden="true" />
        逾期 {span}
      </span>
    )
  }
  if (mins <= 240) {
    return (
      <span className="due-pill is-soon" title={title}>
        <Clock size={12} aria-hidden="true" />
        {span}后到期
      </span>
    )
  }
  return (
    <span className="due-pill dim" title={title}>
      {span}后到期
    </span>
  )
}

function Avatar({ name, index }: { name: string; index: number }) {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  const text = parts.length > 1 ? parts.slice(0, 2).map((word) => word[0]).join('').toUpperCase() : name.slice(0, 1)
  return (
    <i className={'stamp stamp-' + (index % 4)} aria-hidden="true">
      {text || '客'}
    </i>
  )
}

function stageTone(status: string) {
  if (status === 'NEW') return 'mint'
  if (status === 'REPLY_DRAFTED' || status === 'FOLLOW_UP') return 'amber'
  if (status === 'CLOSED') return ''
  return 'blue'
}

type FocusItem = {
  tone: '' | 'is-warn' | 'is-urgent'
  tag: string
  headline: string
  meta: string
  cta: string
  to: string
}

function deriveNextAction(data: Desk, canApprove: boolean): FocusItem {
  const nowMs = Date.now()
  const overdueCase = data.queue.find((item) => Date.parse(item.due) <= nowMs)
  if (overdueCase) {
    return {
      tone: 'is-urgent',
      tag: '优先回复',
      headline: `${overdueCase.customer} · ${overdueCase.subject}`,
      meta: '首次回复已逾期',
      cta: '立即处理',
      to: `/inquiries/${overdueCase.id}`,
    }
  }
  if (data.overdue_tasks > 0) {
    const overdueTask = data.tasks.find((item) => Date.parse(item.due) <= nowMs)
    return {
      tone: 'is-urgent',
      tag: '逾期跟进',
      headline: overdueTask
        ? `${overdueTask.title}（共 ${data.overdue_tasks} 项逾期）`
        : `${data.overdue_tasks} 项跟进任务已逾期`,
      meta: overdueTask ? `询盘 #${overdueTask.inquiry_id}` : '建议优先清理逾期任务',
      cta: '处理跟进',
      to: overdueTask ? `/inquiries/${overdueTask.inquiry_id}` : '/follow-ups',
    }
  }
  const firstCase = data.queue[0]
  if (firstCase) {
    const soon = Date.parse(firstCase.due) - nowMs <= 240 * 60000
    return {
      tone: soon ? 'is-warn' : '',
      tag: soon ? '即将到期' : '下一步处理',
      headline: `${firstCase.customer} · ${firstCase.subject}`,
      meta: [firstCase.country, firstCase.owner || '未分配'].filter(Boolean).join(' · '),
      cta: '打开询盘',
      to: `/inquiries/${firstCase.id}`,
    }
  }
  if (canApprove && (data.reviews ?? 0) > 0) {
    return {
      tone: 'is-warn',
      tag: '待回复审批',
      headline: `${data.reviews} 份客户回复草稿待审核`,
      meta: '复核后即可流转发送',
      cta: '前往审批',
      to: '/approvals',
    }
  }
  const firstTask = data.tasks[0]
  if (firstTask) {
    return {
      tone: '',
      tag: '下一步跟进',
      headline: firstTask.title,
      meta: `询盘 #${firstTask.inquiry_id}`,
      cta: '查看询盘',
      to: `/inquiries/${firstTask.inquiry_id}`,
    }
  }
  return {
    tone: '',
    tag: '当前平稳',
    headline: '暂无待首次回复询盘或逾期任务',
    meta: '可核对已启用资料或整理营销内容',
    cta: '进入营销工作室',
    to: '/marketing',
  }
}

export default function Dashboard() {
  const [data, setData] = useState<Desk>()
  const [knowledge, setKnowledge] = useState<Overview>()
  const [kbError, setKbError] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<'cases' | 'tasks'>('cases')
  const { hasPermission } = useAuth()
  const canApprove = hasPermission('REPLY_APPROVE')

  async function refresh() {
    setBusy(true)
    setError('')
    setKbError(false)
    void desk
      .overview()
      .then(setKnowledge)
      .catch(() => {
        setKnowledge(undefined)
        setKbError(true)
      })
    try {
      setData(await desk.today())
    } catch (caught) {
      setError(prettyError(caught))
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    void refresh()
  }, [])

  const now = new Date()
  const metrics = data
    ? [
        {
          label: '待首次回复',
          n: data.unanswered,
          icon: Inbox,
          link: '/inquiries?scope=open',
          sub: `共 ${data.inquiries} 条询盘`,
          alert: false,
        },
        {
          label: '待跟进',
          n: data.followups,
          icon: CalendarCheck,
          link: '/follow-ups',
          sub: data.overdue_tasks ? `${data.overdue_tasks} 项已逾期` : '暂无逾期任务',
          alert: data.overdue_tasks > 0,
        },
        {
          label: '客户',
          n: data.customers,
          icon: UsersRound,
          link: '/customers',
          sub: data.scope === 'team' ? '团队客户' : '我负责的客户',
          alert: false,
        },
        {
          label: '已成交',
          n: data.won,
          icon: CircleCheckBig,
          link: '/inquiries?scope=won',
          sub: '成交记录',
          alert: false,
        },
      ]
    : []

  const buckets = Object.entries(phase).filter(([key]) => (data?.stages[key] ?? 0) > 0)
  const stageTotal = buckets.reduce((sum, [key]) => sum + (data?.stages[key] ?? 0), 0)
  const onboard=!!data&&hasPermission('SYSTEM_CONFIG')&&data.inquiries===0&&(!data.customers||!data.products)
  const focus = data&&!onboard ? deriveNextAction(data, canApprove) : null
  const kbTotal = knowledge
    ? knowledge.statuses.approved + knowledge.statuses.source_verified + knowledge.statuses.pending_review
    : 0

  return (
    <div className="desk-page stack">
      <header className="pageheading">
        <div>
          <h1 className="page-title">今日工作</h1>
          <p className="page-subtitle">
            <span>{now.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' })}</span>
            <span className="scope-pill">{data?.scope === 'mine' ? '我的业务' : '团队概览'}</span>
          </p>
        </div>
        <div className="day-controls">
        {data&&data.pending_channels>0&&hasPermission('TEAM_VIEW')&&<Link className="desk-arrivals" to="/email-integration">
          <Inbox size={15}/>{data.pending_channels} 封来信待核对<ArrowRight size={14}/>
        </Link>}
        <button className="action" onClick={refresh} disabled={busy}>
          <RefreshCw size={15} className={busy ? 'animate-spin' : ''} />
          刷新
        </button></div>
      </header>

      {error && (
        <p role="alert" className="problem">
          {error}
        </p>
      )}
      {!data && busy && <p className="empty">正在整理今日工作…</p>}

      {data && (
        <>
          {onboard&&<section className="getting-started" aria-label="首次使用">
            <div className="starter-top">
              <div><h2>准备你的工作区</h2><p>先录入产品和客户，或直接接收第一条询盘。</p></div>
              <Link className="action primary" to="/inquiries?new=1">新建询盘 <ArrowRight size={15}/></Link>
            </div>
            <div className="starter-links">
              <Link to="/products"><Boxes size={19}/><strong>添加产品</strong><span>{data.products?'已录入 '+data.products+' 款':'手动添加或导入目录'}</span></Link>
              <Link to="/customers"><UsersRound size={19}/><strong>录入客户</strong><span>{data.customers?'已建档 '+data.customers+' 位':'支持 CSV 和 Excel'}</span></Link>
              <Link to="/email-integration"><Mail size={19}/><strong>接入询盘</strong><span>官网表单和业务邮箱</span></Link>
              <Link to="/knowledge"><BookOpen size={19}/><strong>整理资料</strong><span>{knowledge?.documents?'已有 '+knowledge.documents+' 份资料':'上传手册或常见问题'}</span></Link>
            </div>
          </section>}
          {focus && (
            <section className={`focus-bar ${focus.tone}`.trim()} aria-label="优先行动">
              <div className="focus-main">
                <span className="focus-tag">{focus.tag}</span>
                <div className="focus-copy">
                  <strong>{focus.headline}</strong>
                  {focus.meta && <span>{focus.meta}</span>}
                </div>
              </div>
              <div className="focus-actions">
                <Link className="action primary" to={focus.to}>
                  {focus.cta}
                  <ArrowRight size={14} />
                </Link>
              </div>
            </section>
          )}

          <section className="kpis" aria-label="业务概览">
            {metrics.map(({ label, n, icon: Icon, link, sub, alert }, index) => (
              <Link key={label} to={link} className={'kpi accent-' + index}>
                <span>
                  <Icon size={16} />
                  {label}
                </span>
                <strong>{n}</strong>
                <small className={alert ? 'kpi-alert' : undefined}>{sub}</small>
                <ArrowUpRight size={15} aria-hidden="true" />
              </Link>
            ))}
          </section>

          <div className="desk-grid">
            <section className="sheet">
              <header className="sheet-head">
                <h2>处理队列</h2>
                <Link className="text-link" to={tab === 'cases' ? '/inquiries' : '/follow-ups'}>
                  查看全部
                  <ArrowRight size={14} />
                </Link>
              </header>

              <div className="switcher">
                <button type="button" aria-pressed={tab === 'cases'} onClick={() => setTab('cases')}>
                  待回复 <b>{data.unanswered}</b>
                </button>
                <button type="button" aria-pressed={tab === 'tasks'} onClick={() => setTab('tasks')}>
                  待跟进 <b>{data.followups}</b>
                </button>
              </div>

              {tab === 'cases'
                ? data.queue.map((row, index) => (
                    <Link className="desk-line" key={row.id} to={'/inquiries/' + row.id}>
                      <Avatar name={row.customer} index={index} />
                      <div className="item-main">
                        <strong>{row.customer}</strong>
                        <p>{row.subject}</p>
                        <small>{[row.country, row.owner || '未分配'].filter(Boolean).join(' · ')}</small>
                      </div>
                      <div className="row-end">
                        <span className={'chip ' + stageTone(row.status)}>{phase[row.status] || row.status}</span>
                        {due(row.due)}
                      </div>
                    </Link>
                  ))
                : data.tasks.map((task) => {
                    const prio = priorityMap[task.priority?.toUpperCase?.() || '']
                    return (
                      <Link className="desk-line" key={task.id} to={'/inquiries/' + task.inquiry_id}>
                        <span className="stamp stamp-2" aria-hidden="true">
                          <CalendarCheck size={16} />
                        </span>
                        <div className="item-main">
                          <strong>{task.title}</strong>
                          <div className="item-meta-line">
                            <small>询盘 #{task.inquiry_id}</small>
                            {prio && <span className={'chip ' + prio.tone}>{prio.label}</span>}
                          </div>
                        </div>
                        <div className="row-end">{due(task.due)}</div>
                      </Link>
                    )
                  })}

              {!(tab === 'cases' ? data.queue.length : data.tasks.length) && (
                <div className="empty">
                  <CheckCheck size={22} />
                  {tab === 'cases' ? '没有待首次回复的询盘' : '暂无待跟进任务'}
                </div>
              )}

              {(tab === 'cases' ? data.unanswered : data.followups) > 12 && (
                <div className="footnote">按截止时间列出前 12 项</div>
              )}
            </section>

            <div className="stack small-stack">
              <section className="sheet tools-panel">
                <h2>快捷操作</h2>
                <Link to="/marketing">
                  <i className="stamp stamp-0" aria-hidden="true">
                    <FilePenLine size={16} />
                  </i>
                  <div>
                    <strong>制作营销内容</strong>
                    <small>从产品生成多渠道草稿</small>
                  </div>
                  <ArrowUpRight size={15} aria-hidden="true" />
                </Link>

                <Link to="/knowledge">
                  <i className="stamp stamp-1" aria-hidden="true">
                    <BookOpen size={16} />
                  </i>
                  <div>
                    <strong>查已启用资料</strong>
                    <small>
                      {knowledge
                        ? `${knowledge.statuses.approved} 条可引用 · 共 ${knowledge.documents} 条资料`
                        : kbError
                          ? '本地资料暂时不可用'
                          : '正在读取资料'}
                    </small>
                    {knowledge && kbTotal > 0 && (
                      <span
                        className="kb-mini-bar"
                        aria-label={`已启用 ${knowledge.statuses.approved}，已核验 ${knowledge.statuses.source_verified}，未启用 ${knowledge.statuses.pending_review}`}
                      >
                        {knowledge.statuses.approved > 0 && (
                          <i
                            className="seg-approved"
                            style={{ width: `${(knowledge.statuses.approved / kbTotal) * 100}%` }}
                          />
                        )}
                        {knowledge.statuses.source_verified > 0 && (
                          <i
                            className="seg-verified"
                            style={{ width: `${(knowledge.statuses.source_verified / kbTotal) * 100}%` }}
                          />
                        )}
                        {knowledge.statuses.pending_review > 0 && (
                          <i
                            className="seg-pending"
                            style={{ width: `${(knowledge.statuses.pending_review / kbTotal) * 100}%` }}
                          />
                        )}
                      </span>
                    )}
                  </div>
                  <ArrowUpRight size={15} aria-hidden="true" />
                </Link>

                {canApprove && (
                  <Link to="/approvals">
                    <i className="stamp stamp-2" aria-hidden="true">
                      <FileCheck2 size={16} />
                    </i>
                    <div>
                      <strong>审核客户回复</strong>
                      <small>
                        {data.reviews != null ? `${data.reviews} 份草稿待处理` : '查看待审核回复草稿'}
                      </small>
                    </div>
                    {(data.reviews ?? 0) > 0 && <span className="chip amber">{data.reviews}</span>}
                    <ArrowUpRight size={15} aria-hidden="true" />
                  </Link>
                )}
              </section>

              <section className="sheet pipeline">
                <div className="pipeline-head">
                  <h2>询盘阶段</h2>
                  {stageTotal > 0 && <span className="dim">共 {stageTotal} 条</span>}
                </div>

                {buckets.length === 0 ? (
                  <p className="empty">暂无询盘</p>
                ) : (
                  <>
                    <div className="pipeline-track" aria-hidden="true">
                      {buckets.map(([key, label]) => {
                        const count = data.stages[key] || 0
                        const colorIndex = Math.max(0, stageKeys.indexOf(key)) % 7
                        return (
                          <span
                            key={key}
                            className={`stage-c${colorIndex}`}
                            style={{ width: `${(count / stageTotal) * 100}%` }}
                            title={`${label}：${count} 条`}
                          />
                        )
                      })}
                    </div>

                    {buckets.map(([key, label]) => {
                      const count = data.stages[key] || 0
                      const colorIndex = Math.max(0, stageKeys.indexOf(key)) % 7
                      return (
                        <Link key={key} to={'/inquiries?status=' + key}>
                          <span className="stage-name">
                            <span className={`stage-dot stage-c${colorIndex}`} aria-hidden="true" />
                            {label}
                          </span>
                          <i>
                            <b
                              className={`stage-c${colorIndex}`}
                              style={{ width: `${stageTotal ? (count / stageTotal) * 100 : 0}%` }}
                            />
                          </i>
                          <strong>{count}</strong>
                        </Link>
                      )
                    })}
                  </>
                )}
              </section>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
