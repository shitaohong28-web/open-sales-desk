import {useEffect, useState} from 'react'
import {Globe2, Layers, Mail, PenLine} from 'lucide-react'
import {Link, useSearchParams} from 'react-router-dom'
import {request} from '../api'
import {moment, prettyError} from './service'
import './channel.css'

export type Counts={all:number;website:number;email:number;manual:number}
export type Receipt={
  id:number; channel:'website'|'email'; method:string;state:'accepted'|'review'|'ignored';reason:string
  inquiry_id?:number; arrived_at:string;email:string;company:string;name:string;country:string
  message:string;subject:string;phone:string;models:string;quantity:string;categories:string;requires_identity:boolean
}
export type ChannelStatus={
  counts:Counts;review:number;imap:boolean;interval:number;last_mail:string;mail_result:string
  webhook:boolean;demo:boolean;snapshot:boolean;last_snapshot:string;snapshot_result:string
  can_sync:boolean;folder:string;windows_setup?:boolean;managed?:boolean;locked?:boolean
}
export type Batch={accepted:number;review:number;ignored:number;invalid:number;duplicate:number;has_more?:boolean;unchanged?:boolean;retry?:boolean}
export const channel='/workspace/intake'
export const sourceName=(key:string)=>({website:'官网',email:'邮件',manual:'手动录入',ai_service:'快速分析'}[key]||key)
const via:Record<string,string>={gmail:'历史邮件',imap:'邮箱同步',snapshot:'官网备份',webhook:'网站推送',legacy:'网站表单',eml:'邮件文件'}
export const when=(date:string)=>date?moment(date).toLocaleString('zh-CN',{month:'short',day:'numeric',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}):'尚未同步'
export function SourceTabs({source}:{source:string}){
  const [params]=useSearchParams()
  const [counts,setCounts]=useState<Counts>()
  useEffect(()=>{
    const c=new AbortController()
    request<Counts>(channel+'/counts',{signal:c.signal}).then(setCounts).catch(()=>{})
    return ()=>c.abort()
  },[source])
  return <nav aria-label="按询盘来源筛选" className="source-tabs">
    {([['all','全部来源',Layers],['website','官网',Globe2],['email','邮箱',Mail],['manual','手动',PenLine]] as const).map(([v,label,I])=>{
      const next=new URLSearchParams(params)
      if(v==='all')next.delete('source');else next.set('source',v)
      next.delete('new')
      return <Link key={v} to={'/inquiries?'+next.toString()} aria-current={(source||'all')===v?'page':undefined}>
        <I size={15}/>{label}{counts&&<b title="该来源全部询盘">{counts[v]}</b>}
      </Link>
    })}
  </nav>
}
export function Letter({item}:{item:Receipt}){
  const Icon=item.channel==='website'?Globe2:Mail
  return <div className="letter">
    <div className="letter-origin"><Icon size={15}/>{sourceName(item.channel)} · {via[item.method]||item.method}
      <time dateTime={item.arrived_at}>{when(item.arrived_at)}</time></div>
    {item.subject&&<strong>{item.subject}</strong>}
    <div className="letter-from">{[item.company,item.name,item.country,item.email].filter(Boolean).join(' · ')}</div>
    <p dir="auto">{item.message||'请核对下方需求及原件。'}</p>
    {item.categories&&<div>产品品类　{item.categories}</div>}
    {item.models&&<div>产品需求　{item.models}</div>}
    {item.quantity&&<div>采购数量　{item.quantity}</div>}
    {item.phone&&<div>联系方式　{item.phone}</div>}
    {item.reason&&<small>{item.reason}</small>}
  </div>
}
export function ChannelHistory({id}:{id:number}){
  const [messages,setMessages]=useState<Receipt[]>([])
  const [error,setError]=useState('')
  useEffect(()=>{
    const c=new AbortController()
    request<Receipt[]>(channel+'/history/'+id,{signal:c.signal}).then(setMessages).catch(e=>{if(!c.signal.aborted)setError(prettyError(e))})
    return ()=>c.abort()
  },[id])
  if(error)return <p role="alert">{error}</p>
  if(!messages.length)return null
  return <section className="card receipt-history">
    <h2><Mail size={18}/>收到的来信 <span>{messages.length}</span></h2>
    {messages.length>1&&<p className="dim">分析、产品匹配与起草回复会参考原询盘和最近 5 封已关联的补充来信。</p>}
    {messages.map((m,i)=><details key={m.id} open={i===0&&messages.length>1}>
      <summary>{when(m.arrived_at)}　{m.subject||sourceName(m.channel)+'提交'}</summary>
      <Letter item={m}/>
    </details>)}
  </section>
}
