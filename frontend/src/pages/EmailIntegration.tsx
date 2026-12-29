import {useEffect,useRef,useState} from 'react'
import {Link} from 'react-router-dom'
import {ArrowRight,Check,ChevronDown,FileUp,Globe2,Inbox,Link2,Loader2,Mail,RefreshCw,ShieldCheck,X} from 'lucide-react'
import {request} from '../api'
import {prettyError} from '../workspace/service'
import {channel,Letter,sourceName,when,type Batch,type ChannelStatus,type Receipt} from '../workspace/Channel'
import {MailboxSetup} from '../workspace/MailboxSetup'

type Tab = 'review'|'accepted'
type Target = {id:number;title:string;created_at:string}
type Page = {items:Receipt[];more:boolean}
function report(r:Batch){
  if(r.unchanged)return '已核对，官网备份没有变化。'
  return '入库 '+r.accepted+' 封，待核对 '+r.review+' 封，重复 '+r.duplicate+' 封，跳过 '+r.ignored+' 封，格式异常 '+r.invalid+' 封。'+(r.retry?'进度已保留，异常项下次重试。':r.has_more?'还有更多，请再次同步。':'')
}

function Decision({entry,disabled,decide}:{entry:Receipt;disabled:boolean;decide:(decision:string,id?:number,email?:string)=>void}){
  const [targets,setTargets]=useState<Target[]>([])
  const [link,setLink]=useState(false)
  const [pick,setPick]=useState('')
  const [address,setAddress]=useState('')
  const [confirm,setConfirm]=useState(false)
  const [error,setError]=useState('')
  const valid=!entry.requires_identity||/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address.trim())
  useEffect(()=>{
    if(!link)return
    const c=new AbortController()
    request<Target[]>(channel+'/records/'+entry.id+'/matches',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({corrected_email:address||undefined}),signal:c.signal})
      .then(rows=>setTargets(rows)).catch(e=>{if(!c.signal.aborted)setError(prettyError(e))})
    return ()=>c.abort()
  },[link,entry.id,address])
  return <div className="intake-decide">
    {entry.requires_identity&&<label>请对照原件，填写已核实的客户邮箱
      <input type="email" value={address} placeholder="name@example.com" onChange={e=>{setLink(false);setAddress(e.target.value);setPick('');setError('')}}/>
    </label>}
    {link&&<div className="intake-associate">
      <label>同一邮箱的原询盘
        <select value={pick} onChange={e=>setPick(e.target.value)}>
          <option value="">{targets.length?'请选择原询盘':'暂无可关联询盘'}</option>
          {targets.map(t=><option key={t.id} value={t.id}>#{t.id}　{t.title} · {when(t.created_at)}</option>)}
        </select>
      </label>
      <button className="btn-primary" disabled={!pick||disabled||!valid} onClick={()=>decide('link',Number(pick),address)}>确认关联</button>
      {error&&<p role="alert">{error}</p>}
    </div>}
    {confirm?<div className="intake-line">
      <p>排除后仅在本机保留去重标记，邮箱原件不变。</p>
      <button className="btn-secondary" onClick={()=>setConfirm(false)}>取消</button>
      <button disabled={disabled} className="btn-primary" onClick={()=>decide('ignore')}>确认排除</button>
    </div>:<div className="intake-line">
      <button disabled={disabled||!valid} className="btn-primary" onClick={()=>decide('accept',undefined,address)}><Check size={16}/>录为新询盘</button>
      <button disabled={disabled||!valid} className="btn-secondary" onClick={()=>setLink(!link)}><Link2 size={15}/>{link?'取消关联':'关联已有询盘'}</button>
      <button disabled={disabled} className="btn-secondary" onClick={()=>setConfirm(true)}><X size={15}/>排除</button>
    </div>}
  </div>
}
export default function EmailIntegration(){
  const [status,setStatus]=useState<ChannelStatus>()
  const [page,setPage]=useState<Page>({items:[],more:false})
  const [tab,setTab]=useState<Tab>('review')
  const [offset,setOffset]=useState(0)
  const [loading,setLoading]=useState(true)
  const [busy,setBusy]=useState('')
  const [error,setError]=useState('')
  const [note,setNote]=useState('')
  const [opened,setOpened]=useState<number>()
  const [revision,refresh]=useState(0)
  const file=useRef<HTMLInputElement>(null)
  const [showSetup,setShowSetup]=useState(false)
  useEffect(()=>{
    const c=new AbortController()
    setLoading(true);setError('')
    Promise.all([request<ChannelStatus>(channel+'/status',{signal:c.signal}),request<Page>(channel+'/records?state='+tab+'&offset='+offset,{signal:c.signal})])
      .then(([s,p])=>{
        if(c.signal.aborted)return
        setStatus(s);setPage(p)
        if(!p.items.length&&offset>0)setOffset(o=>Math.max(o-20,0))
      }).catch(e=>{if(!c.signal.aborted)setError(prettyError(e))})
      .finally(()=>{if(!c.signal.aborted)setLoading(false)})
    return ()=>c.abort()
  },[tab,offset,revision])
  const working=!!busy||loading
  function change(t:Tab){setTab(t);setOffset(0);setOpened(undefined)}
  async function submit(path:string,options?:RequestInit){
    if(working)return
    setBusy(path);setError('');setNote('')
    try{
      if(path.startsWith('/records/')){
        const item=await request<Receipt>(channel+path,{method:'POST',...options})
        setNote(item.inquiry_id?'已归入询盘 #'+item.inquiry_id+'，可在「已接收」查看。':'已排除这封来信。')
        setOpened(undefined)
      }else{
        const result=await request<Batch>(channel+path,{method:'POST',...options})
        setNote(report(result))
        if(result.review)change('review')
        else if(result.accepted)change('accepted')
      }
      refresh(v=>v+1)
    }catch(e){setError(prettyError(e))}
    finally{setBusy('')}
  }
  const web=status?.webhook||status?.snapshot
  return <main className="intake-page">
    <header className="intake-head"><div><h1 className="page-title">渠道接入</h1>
      <p className="page-subtitle">官网和邮箱来信集中处理，同一笔询盘保留完整往来。</p></div>
      <div className="intake-line">
        {status?.can_sync&&<Link className="btn-secondary" to="/ai-usage">AI 接入与用量<ArrowRight size={15}/></Link>}
        <Link className="btn-secondary" to="/inquiries"><Inbox size={16}/>询盘收件箱</Link>
      </div>
    </header>
    <div className="intake-grid">
      <section className="card intake-panel">
        <div className="intake-head"><h2><Globe2 size={19}/>官网表单</h2>
          <span className={'connection '+(web?'on':'')}>{status?(status.snapshot?'本地备份':status.webhook?'推送已开启':'等待接入'):'检查中'}</span></div>
        <Link className="intake-total" to="/inquiries?source=website"><b>{status?.counts.website??'—'}</b> 条官网询盘 <ArrowRight size={16}/></Link>
        <p>{status?.snapshot?'每 5 分钟检查本机已校验的官网备份。也会识别邮箱内的表单通知。':status?.webhook?'已接受网站服务器的授权推送。请为每条提交保留唯一编号。':'可接收网站服务端推送，或从邮箱导入表单通知。'}</p>
        {status?.snapshot&&<small>{status.snapshot_result||'等待首次检查'}{status.last_snapshot&&' · '+when(status.last_snapshot)}</small>}
        <div className="intake-foot">
          {status?.can_sync&&status.snapshot&&<button className="btn-secondary" onClick={()=>submit('/snapshot/sync')} disabled={working}><RefreshCw size={15} className={busy==='/snapshot/sync'?'animate-spin':''}/>检查备份</button>}
          <details><summary>网站接入方法</summary>
            <p>在服务端设置 SALES_WEBSITE_KEY，至少 32 位。由网站后端向 <code>/api/workspace/intake/website</code> 提交 JSON，在 X-Sales-Key 请求头传密钥。密钥只保存在服务端。</p>
            <p>必填字段为 inquiry_id、name、email 和 message。重复编号且内容有变时需核对。</p>
          </details>
        </div>
      </section>
      <section className="card intake-panel">
        <div className="intake-head"><h2><Mail size={19}/>业务邮箱</h2>
          <span className={'connection '+(status?.imap?'on':'')}>{status?(status.imap?(status.interval?'定时同步':'手动同步'):'未连接'):'检查中'}</span></div>
        <Link className="intake-total" to="/inquiries?source=email"><b>{status?.counts.email??'—'}</b> 条邮件询盘 <ArrowRight size={16}/></Link>
        <p>{status?.imap?'只读 · '+status.folder+(status.interval?' · 每 '+Math.ceil(status.interval/60)+' 分钟同步':' · 点击同步收取来信'):'导入原始邮件文件，或连接专用业务邮箱。每批最多 20 封，单封 2 MB，合计 12 MB。'}</p>
        {status?.last_mail&&<small>{status.mail_result} · {when(status.last_mail)}</small>}
        <div className="intake-foot">
          {status?.can_sync&&status.imap&&<button className="btn-primary" disabled={working} onClick={()=>submit('/mail/sync')}><RefreshCw size={15} className={busy==='/mail/sync'?'animate-spin':''}/>同步邮件</button>}
          {status?.can_sync&&<button className={status.imap?'text-link':'btn-primary'} aria-expanded={showSetup} aria-controls="mailbox-settings" onClick={()=>setShowSetup(!showSetup)}>
            {showSetup?'收起设置':status.imap?'连接设置':'连接邮箱'}<ChevronDown size={14}/></button>}
          <input hidden type="file" multiple accept=".eml,message/rfc822" ref={file} onChange={e=>{
            const files=Array.from(e.target.files||[]);e.target.value=''
            if(!files.length)return
            if(files.length>20||files.some(f=>!f.name.toLowerCase().endsWith('.eml')||f.size>2097152)||files.reduce((sum,f)=>sum+f.size,0)>12582912){
              setError('请选择 1–20 封 .eml 邮件，单封不超过 2 MB，合计不超过 12 MB。');return
            }
            const form=new FormData();files.forEach(f=>form.append('files',f));void submit('/eml',{body:form})
          }}/>
          <button className="btn-secondary" disabled={working} onClick={()=>file.current?.click()}><FileUp size={16}/>导入 .eml</button>
        </div>
      </section>
    </div>
    {status&&showSetup&&<MailboxSetup status={status} changed={()=>{setShowSetup(false);refresh(x=>x+1)}}/>}
    {status?.demo&&<div className="intake-privacy"><ShieldCheck size={16}/>当前为演示库，请仅使用测试邮件。正式工作台使用独立数据库。</div>}
    {error&&<p role="alert" className="intake-error">{error}</p>}
    {note&&<p role="status" className="intake-note">{note}</p>}
    <section className="card intake-log">
      <div className="intake-head">
        <div className="intake-controls" role="group" aria-label="接收记录">
          <button aria-pressed={tab==='review'} onClick={()=>change('review')}>待核对 <b>{status?.review??'—'}</b></button>
          <button aria-pressed={tab==='accepted'} onClick={()=>change('accepted')}>已接收</button>
        </div>
        <button className="intake-reload" title="刷新接收记录" disabled={working} onClick={()=>refresh(v=>v+1)}><RefreshCw size={15}/>刷新</button>
      </div>
      {loading?<div className="intake-empty"><Loader2 className="animate-spin" size={22}/>正在读取…</div>:!page.items.length?
        <div className="intake-empty"><Check size={24}/><strong>{tab==='review'?'暂时没有待核对的来信':'还没有接收记录'}</strong>
        <p>{tab==='review'?'来源不明、内容冲突或需要关联的来信会出现在这里。':'官网或邮件入库后，可以从这里打开对应询盘。'}</p></div>:
        page.items.map(item=><article className="intake-row" key={item.id}>
          <button className="receipt-summary" aria-expanded={opened===item.id} onClick={()=>setOpened(opened===item.id?undefined:item.id)}>
            <span className={'ch-icon '+item.channel}>{item.channel==='website'?<Globe2 size={17}/>:<Mail size={17}/>} {sourceName(item.channel)}</span>
            <span><strong>{item.company||item.name||item.email}</strong><small>{item.subject||item.message||item.models}</small></span>
            <span className="receipt-reason">{item.reason}</span>
            <time>{when(item.arrived_at)}</time>
            <ChevronDown size={16}/>
          </button>
          {opened===item.id&&<div className="intake-open">
            <Letter item={item}/>
            {item.state==='review'?<Decision entry={item} disabled={working} decide={(decision,id,email)=>submit('/records/'+item.id,{headers:{'Content-Type':'application/json'},body:JSON.stringify({decision,inquiry_id:id,corrected_email:email||undefined})})}/>:
              item.inquiry_id?<Link className="btn-primary" to={'/inquiries/'+item.inquiry_id}>打开询盘 #{item.inquiry_id}<ArrowRight size={16}/></Link>:<small>关联询盘已移除</small>}
          </div>}
        </article>)}
      {(offset>0||page.more)&&<div className="intake-line page-actions">
        <button className="btn-secondary" disabled={working||offset===0} onClick={()=>{setOffset(offset-20);setOpened(undefined)}}>上一页</button>
        第 {Math.floor(offset/20)+1} 页
        <button className="btn-secondary" disabled={working||!page.more} onClick={()=>{setOffset(offset+20);setOpened(undefined)}}>下一页</button>
      </div>}
    </section>
  </main>
}
