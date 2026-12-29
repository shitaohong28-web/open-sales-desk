import {useRef,useState} from 'react'
import {KeyRound,ShieldCheck} from 'lucide-react'
import {saveLocalSettings} from '../api'
import {prettyError} from './service'
import {channel,type ChannelStatus} from './Channel'

export function MailboxSetup({status,changed}:{status:ChannelStatus;changed:()=>void}){
  const [provider,setProvider]=useState('google')
  const [user,setUser]=useState('')
  const secret=useRef<HTMLInputElement>(null)
  const [interval,setIntervalValue]=useState(300)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [confirm,setConfirm]=useState(false)
  async function save(disconnect=false){
    if(busy)return
    setBusy(true);setError('')
    try{
      const payload=disconnect?{disconnect:true}:{user:user.trim(),provider,interval,password:secret.current?.value}
      await saveLocalSettings(channel+'/mail/setup',payload)
      changed()
    }catch(e){setError(prettyError(e))}
    finally{if(secret.current)secret.current.value='';setBusy(false)}
  }
  return <section className="card intake-panel" id="mailbox-settings">
    <h2><KeyRound size={18}/>{status.imap?'业务邮箱设置':'连接业务邮箱'}</h2>
    {status.demo?<p>演示版已关闭真实邮箱接入，请在正式工作台设置。</p>:status.locked?<p>请使用最初保存密码的 Windows 账户打开工作台。当前账号无法解密原有设置。</p>:
    status.windows_setup?
    <form className="account-form" autoComplete="off" onSubmit={e=>{e.preventDefault();void save()}}>
      <p>仅连接用于收询盘的邮箱。首次同步检查收件箱最近 50 封，之后只读新增邮件。疑似询盘会在本机留存，管理员和销售经理可以核对。</p>
      <div className="intake-fields">
        <label>邮箱服务<select disabled={busy} value={provider} onChange={e=>{
          if(secret.current)secret.current.value=''
          setConfirm(false);setProvider(e.target.value)
        }}>
          <option value="google">Gmail / Google Workspace</option><option value="qq">QQ 邮箱</option><option value="163">网易 163</option>
        </select></label>
        <label>业务邮箱<input type="email" required value={user} onChange={e=>setUser(e.target.value)} placeholder="sales@example.com" autoComplete="off"/></label>
        <label>{provider==='google'?'应用专用密码':'邮箱授权码'}<input type="password" required ref={secret} autoComplete="off" placeholder="请勿填写账号登录密码" minLength={5} maxLength={256}/></label>
        <label>工作台运行期间<select value={interval} onChange={e=>setIntervalValue(Number(e.target.value))}>
          <option value={0}>仅手动收取</option><option value={300}>每 5 分钟</option><option value={900}>每 15 分钟</option><option value={3600}>每小时</option>
        </select></label>
      </div>
      <p>{provider==='google'?'在 Google 账号的安全设置中为工作台生成应用专用密码。':'请在邮箱设置中开启 IMAP，并为工作台生成独立授权码。'}若服务商不支持该方式，可从邮件客户端导出 .eml 后导入。</p>
      <div className="intake-privacy"><ShieldCheck size={16}/>只读收件箱，不发信、不改变已读状态。凭据由当前 Windows 账户加密保存。无需启用外部模型。</div>
      <div className="intake-line">
        <button className="btn-primary" disabled={busy} type="submit">{busy?'正在核验…':interval?'验证并开启同步':'验证并保存'}</button>
        {status.managed&&<button className="btn-secondary" disabled={busy} type="button" onClick={()=>confirm?save(true):setConfirm(true)}>
          {confirm?'确认移除本机凭据并停止收取':'断开连接'}</button>}
        {confirm&&<button className="btn-secondary" disabled={busy} type="button" onClick={()=>setConfirm(false)}>取消</button>}
      </div>
      {error&&<p role="alert" className="intake-error">{error}</p>}
    </form>:<div><p>{status.imap?'邮箱由服务端管理。':'在服务启动环境中配置只读 IMAP。'}配置项为 SALES_IMAP_HOST、SALES_IMAP_USER 和 SALES_IMAP_PASSWORD。端口默认 993，使用 TLS。定时收取可设置 SALES_IMAP_SYNC_SECONDS 为 300，重启后生效。</p>
      <p>仅用于专门的业务邮箱。首批读取最近 50 封，后续仅处理新来信。应用密码请保存在本机配置中。</p></div>}
  </section>
}
