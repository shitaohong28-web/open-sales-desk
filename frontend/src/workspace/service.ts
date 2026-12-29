import { request } from '../api'
import type { ProductMarketingContent } from '../types'

export type Mode = {
  ai: 'mock' | 'blocked' | 'external'
  model: string
  email: string
  demo: boolean
  used_calls?: number
  daily_calls?: number
  reason?: string
  ai_setup?: {
    source: 'windows' | 'environment' | 'server' | 'locked'
    saved?: boolean
    enabled?: boolean
    revision?: string
    project?: string
  }
}
export interface Desk {
  scope: 'team' | 'mine'
  products: number
  inquiries: number
  unanswered: number
  customers: number
  followups: number
  overdue_tasks: number
  won: number
  reviews: number | null
  pending_channels: number
  stages: Record<string, number>
  queue: {id:number; customer:string; country:string; subject:string; status:string; owner:string|null; due:string}[]
  tasks: {id:number; inquiry_id:number; title:string; priority:string; due:string}[]
  mode: Mode
}
export type Hit = {kind:'inquiry'|'customer'|'product'; id:number; title:string; detail:string}
type Totals = {documents:number;chunks:number;statuses:{approved:number;source_verified:number;pending_review:number}}
export type Overview = Totals & {categories:(Totals & {category:string})[]}
export type Evidence = {document_name:string; content:string; category:string; score:number; status:string; provenance:{
  shared_document_id:number;shared_chunk_id:number;version?:number;source_sha256:string;content_sha256:string
}}
export type Format = ProductMarketingContent['content_type']
export type State = 'DRAFT'|'REVIEWING'|'APPROVED'|'RETURNED'|'ARCHIVED'
export type Draft = Omit<ProductMarketingContent,'status'> & {
  submit_hint?:string;status:State;product_name:string;model_number:string;sku:string;is_latest:boolean;can_edit:boolean
  can_submit:boolean;can_review:boolean;review_note:string;reviewed_by:number|null;submitted_by:number|null;revision:string
}
export type Studio = {products:{id:number;product_name:string;model_number:string;sku:string}[];items:Draft[]
  stats:Record<State|'total'|'latest',number>;can_write:boolean;shared_enabled:boolean}
const post = <T,>(path:string, body:unknown) => request<T>('/workspace/'+path,{
  method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
})
export const desk = {
  mode:()=>request<Mode>('/workspace/mode'),
  today:()=>request<Desk>('/workspace/today'),
  search:(q:string,signal:AbortSignal)=>request<Hit[]>('/workspace/search?q='+encodeURIComponent(q),{signal}),
  overview:()=>request<Overview>('/workspace/knowledge/overview'),
  knowledge:(query:string,category?:string)=>post<{results:Evidence[]}>('knowledge/search',{query,category:category||undefined,limit:8}),
  marketing:()=>request<Studio>('/workspace/marketing'),
  generate:(product_id:number,content_type:Format,language:string,expected_version:number)=>
    post<Draft>('marketing/generate',{product_id,content_type,language,expected_version}),
  version:(row:Draft,title:string,content:string)=>post<Draft>('marketing/'+row.id+'/versions',{revision:row.revision,title,content}),
  submit:(row:Draft)=>post<Draft>('marketing/'+row.id+'/submit',{revision:row.revision}),
  review:(row:Draft,decision:'APPROVED'|'RETURNED',note:string)=>
    post<Draft>('marketing/'+row.id+'/review',{revision:row.revision,decision,note}),
}
export function prettyError(e:unknown) {
  return e instanceof Error ? (e.message==='Failed to fetch'?'暂时无法连接本地服务，请稍后重试':e.message) : '操作失败，请重试'
}
export function moment(value:string) {
  return new Date(/[Zz]|[+-]\d\d:\d\d$/.test(value)?value:value+'Z')
}
export const phase:Record<string,string> = {NEW:'新询盘', ANALYZED:'已分析', PRODUCT_MATCHED:'已匹配', REPLY_DRAFTED:'回复草稿',REPLIED:'已回复', FOLLOW_UP:'待跟进',CLOSED:'已关闭'}
export const kind:Record<string,string> = {
  product:'产品',manufacturing:'生产能力',company:'公司资料',export:'出口',asset:'图片素材',sales:'销售',unclassified:'待分类',quality:'质量',shipping:'运输',payment:'付款'
}


export function productLabel(model:string,name:string) {
  const code=(model||'').trim(), title=(name||'').trim()
  if(!code||title.toLowerCase().includes(code.toLowerCase()))return title||code
  return title?code+' · '+title:code
}
