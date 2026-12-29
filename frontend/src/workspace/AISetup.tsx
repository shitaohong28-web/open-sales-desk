import { KeyRound, ShieldCheck } from 'lucide-react'
import { useRef, useState } from 'react'
import { saveLocalSettings } from '../api'
import { prettyError, type Mode } from './service'
import './channel.css'

type Action = 'save' | 'enable' | 'disable' | 'remove'
const notices: Record<Action, string> = {
  save: '配置已在本机加密保存，仍使用本地规则。确认启用后，首次实际请求才会验证密钥。',
  enable: '已允许使用此项目的额度。实际结果取决于服务商权限和余额。',
  disable: '已恢复本地处理。此前已提交的请求仍可能产生费用。',
  remove: '已移除本机模型设置，当前使用本地规则。',
}

export function AISetup({ mode, changed, loading }: {
  mode: Mode
  changed: (message: string) => Promise<void>
  loading: boolean
}) {
  const setup = mode.ai_setup
  const secret = useRef<HTMLInputElement>(null)
  const [editing, setEditing] = useState(false)
  const [confirm, setConfirm] = useState<'enable' | 'remove' | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const disabled = loading || busy
  const [project, setProject] = useState(setup?.project ?? '')
  const [model, setModel] = useState(setup?.saved ? mode.model : '')
  const [cap, setCap] = useState(String(mode.daily_calls || 10))

  async function apply(action: Action) {
    if (disabled || !setup?.revision) return
    setBusy(true)
    setError('')
    try {
      const payload = action === 'save' ? {
        project: project.trim(), model: model.trim(), daily_calls: Number(cap),
        api_key: secret.current?.value.trim(),
      } : action === 'enable' ? { consent: true } : {}
      const result = await saveLocalSettings<{recorded: boolean}>('/workspace/ai/setup',
        { action, revision: setup.revision, ...payload })
      await changed(notices[action] + (result.recorded ? '' : ' 操作记录未写入，请检查本地数据库。'))
    } catch (e) {
      setError(prettyError(e))
    } finally {
      if (secret.current) secret.current.value = ''
      setBusy(false)
    }
  }

  return <section className="intake-page" aria-label="外部模型接入">
    <div className="card intake-panel">
      <div className="intake-head">
        <h2><KeyRound size={18}/>OpenAI 接入</h2>
        <span className={'connection' + (mode.ai === 'external' ? ' on' : '')}>
          {mode.ai === 'external' ? '已启用' : mode.ai === 'blocked' ? '请求被阻止' :
            setup?.saved ? '已保存 · 未启用' : '本地规则'}
        </span>
      </div>
      <p>启用后，团队分析询盘和起草回复时会向 OpenAI 提交询盘文本。回复还会附上匹配产品和已批准的知识片段。收信、产品匹配、知识检索和营销模板仍在本机处理。</p>
      {(setup?.saved || mode.ai !== 'mock') && <div>
        <strong className="block break-all">{mode.model}</strong>
        {setup?.project && <p>项目 {setup.project}</p>}
        <p>本工作区今日已尝试 {mode.used_calls ?? 0} 次，日上限 {mode.daily_calls ?? 0} 次。按 UTC 日期重置，失败也计入。</p>
      </div>}
      {mode.ai === 'blocked' && <p role="alert" className="intake-error">{mode.reason}</p>}
      {setup?.source === 'locked' ? <p role="alert" className="intake-error">无法读取本机加密设置，外部模型已关闭。请使用原 Windows 账户检查配置。</p>
        : setup?.source === 'windows' ? <>
          {editing ? <form className="account-form" autoComplete="off" onSubmit={e=>{
            e.preventDefault()
            void apply('save')
          }}>
            <fieldset className="intake-fields" disabled={disabled}>
              <label>OpenAI 项目 ID
                <input required autoComplete="off" spellCheck={false} placeholder="proj_…" maxLength={125}
                  value={project} onChange={e=>setProject(e.target.value)}/>
              </label>
              <label>支持结构化输出的模型 ID
                <input required autoComplete="off" spellCheck={false} placeholder="填写项目可用的模型名称" maxLength={120}
                  value={model} onChange={e=>setModel(e.target.value)}/>
              </label>
              <label>项目 API 密钥
                <input type="password" ref={secret} required autoComplete="off" spellCheck={false}
                  placeholder={setup.saved ? '请重新输入，原密钥不会显示' : '仅填写该项目的密钥'} maxLength={503}/>
              </label>
              <label>每天最多尝试次数
                <input type="number" min={1} max={10000} step={1} required value={cap}
                  onChange={e=>setCap(e.target.value)}/>
              </label>
            </fieldset>
            <div className="intake-privacy"><ShieldCheck size={17}/>密钥由当前 Windows 账户加密保存。保存只检查格式，会切回本地处理，不会发起测试请求。</div>
            <div className="intake-line">
              <button type="submit" disabled={disabled} className="btn-primary">保存配置，暂不启用</button>
              <button type="button" disabled={disabled} className="btn-secondary" onClick={()=>{setEditing(false);setError('')}}>取消</button>
            </div>
          </form> : confirm ? <>
            <div className="intake-privacy"><ShieldCheck size={17}/>{confirm === 'enable'
              ? '此操作对整个工作区生效。请确认有权把上述数据交给 OpenAI 处理，并接受自有项目的计费。次数上限无法保证账单金额。'
              : '将停用外部处理并删除本机加密密钥。日计数和历史记录会保留，服务商端的密钥不会撤销。'}</div>
            <div className="intake-line">
              <button className="btn-primary" disabled={disabled} onClick={()=>void apply(confirm)}>
                {confirm === 'enable' ? '我确认授权并启用' : '确认移除'}
              </button>
              <button className="btn-secondary" disabled={disabled} onClick={()=>{setConfirm(null);setError('')}}>取消</button>
            </div>
          </> : <div className="intake-line">
            {setup.saved && (setup.enabled
              ? <button className="btn-primary" disabled={disabled} onClick={()=>void apply('disable')}>停用外部模型</button>
              : <button className="btn-primary" disabled={disabled} onClick={()=>setConfirm('enable')}>启用外部模型</button>)}
            <button className={setup.saved?'btn-secondary':'btn-primary'} disabled={disabled} onClick={()=>setEditing(true)}>
              {setup.saved ? '更换配置' : '连接自己的 OpenAI 项目'}
            </button>
            {setup.saved && <button disabled={disabled} className="btn-secondary" onClick={()=>setConfirm('remove')}>移除配置</button>}
          </div>}
        </> : <details>
          <summary className="cursor-pointer font-medium">{setup?.source === 'environment' ? '服务端已管理接入，查看配置方法' : '在服务端配置自己的项目'}</summary>
          <p className="mt-2">在私有 .env 配置 OPENAI_PROJECT、OPENAI_MODEL、OPENAI_API_KEY 和 SALES_AI_DAILY_CALLS（1 至 10000）。确认数据授权与费用后设置 SALES_AI_ENABLED=1 和 MOCK_AI=false，重启服务生效。停用时设为 SALES_AI_ENABLED=0 和 MOCK_AI=true 后重启。</p>
        </details>}
      {error && <p role="alert" className="intake-error">{error}</p>}
      <p>外部请求由你自己的 API 项目计费。这里显示调用次数，余额和实际费用请在服务商处核对。</p>
    </div>
  </section>
}
