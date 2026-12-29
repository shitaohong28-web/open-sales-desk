import {useEffect,useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import {ArrowRight, BookOpen, Check, ChevronRight, Clipboard, FilePenLine, History, RefreshCw, Save, ShieldCheck, Sparkles} from 'lucide-react'
import {desk,productLabel,prettyError,moment,type Draft,type Format,type State,type Studio} from '../workspace/service'

const formats:Record<Format,string>={DESCRIPTION:'产品介绍',SELLING_POINTS:'核心卖点',EMAIL:'开发邮件',WHATSAPP:'WhatsApp',SEO:'搜索摘要',BROCHURE:'图册文案'}
const states:Record<State,string>={DRAFT:'草稿',REVIEWING:'待审核',APPROVED:'已批准',RETURNED:'已退回',ARCHIVED:'已归档'}
const warnings:Record<string,string>={UNVERIFIED_INVENTORY:'库存需确认',UNVERIFIED_GUARANTEE:'保证条款需确认',UNVERIFIED_PERFORMANCE:'性能需确认',UNVERIFIED_CLAIM:'存在未核实的商务声明',UNVERIFIED_SIZE:'尺寸需确认',UNVERIFIED_CERTIFICATION:'认证需确认',UNVERIFIED_PRICE:'价格需确认',UNVERIFIED_MOQ:'起订量需确认',UNVERIFIED_DELIVERY:'交期需确认',UNVERIFIED_PAYMENT:'付款条件需确认',UNVERIFIED_MATERIAL:'材质需确认'}
const fields:Record<string,string>={product_name:'产品名称',name:'名称',model_number:'型号',category:'分类',selling_points:'卖点',description:'产品描述'}
function Reference({item}:{item:Record<string,unknown>}){
  const field=String(item.field||'')
  const shared=item.type==='KNOWLEDGE_CHUNK'
  const hash=String(item.source_sha256||'')
  return <div>
    <strong>{shared?'已批准知识':'产品目录'} · {fields[field]||field}</strong>　{String(item.value||'')}
    {shared&&<span>{String(item.document_name||'')} · 版本 {String(item.version||'')}</span>}
    {hash&&<span title={hash}>来源指纹 {hash.slice(0,14)}…</span>}
  </div>
}
function family(row:Draft,pid:number,format:Format,lang:string){return row.product_id===pid&&row.content_type===format&&row.language===lang}

export default function StudioPage(){
  const [params]=useSearchParams()
  const [studio,setStudio]=useState<Studio>()
  const [id,setId]=useState(Number(params.get('product'))||0)
  const [format,setFormat]=useState<Format>('DESCRIPTION')
  const [lang,setLang]=useState('en')
  const [version,setVersion]=useState<number>()
  const [status,setStatus]=useState('')
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [note,setNote]=useState('')
  const [toast,setToast]=useState('')
  const [edit,setEdit]=useState<{title:string;content:string}>()
  const [filter,setFilter]=useState('')
  const product=studio?.products.find(p=>p.id===id)
  const series=studio?.items.filter(d=>family(d,id,format,lang)).sort((a,b)=>b.version-a.version)||[]
  const latest=series[0]
  const row=series.find(d=>d.id===version)||latest
  const saved=studio?.items.filter(d=>d.is_latest&&(!status||d.status===status))||[]
  const products=studio?.products.filter(p=>[p.model_number,p.product_name,p.sku].join(' ').toLowerCase().includes(filter.trim().toLowerCase()))||[]
  const dirty=!!edit&&(edit.title!==row?.title||edit.content!==row?.content)
  function reset(){
    if(dirty&&!confirm('放弃当前尚未保存的编辑？'))return false
    setNote('');setToast('');setEdit(undefined);setVersion(undefined);setError('');return true
  }
  async function load(){
    const next=await desk.marketing()
    setStudio(next)
    setId(old=>next.products.some(p=>p.id===old)?old:(next.products[0]?.id||0))
  }
  const reload=()=>{if(reset()){setBusy(true);load().catch(e=>setError(prettyError(e))).finally(()=>setBusy(false))}}
  useEffect(()=>{reload()},[])
  useEffect(()=>{
    if(!dirty)return
    function protect(e:BeforeUnloadEvent){e.preventDefault();e.returnValue=''}
    window.addEventListener('beforeunload',protect)
    return ()=>window.removeEventListener('beforeunload',protect)
  },[dirty])
  async function mutate(action:()=>Promise<Draft>,message:string){
    if(busy)return
    setBusy(true);setError('');setToast('')
    try{
      const result=await action()
      setEdit(undefined);setNote('');setVersion(result.id);setToast(message)
      try{await load()}catch{setError('已保存，刷新列表失败。请点击刷新后继续。')}
    }catch(e){setError(prettyError(e))}
    finally{setBusy(false)}
  }
  function view(d:Draft){
    if(!reset())return
    setFilter('');setId(d.product_id||0);setFormat(d.content_type);setLang(d.language);setVersion(d.id)
    window.scrollTo({top:0,behavior:'smooth'})
  }
  return <div className="stack">
    <header className="pageheading"><div><h1 className="page-title">营销工作室</h1><p className="page-subtitle">选择产品，从文案草稿到人工复核。所有内容仅保存在内部。</p></div>
      <button className="action" onClick={reload} disabled={busy}><RefreshCw size={15}/>刷新</button></header>
    {error&&<p role="alert" className="problem">{error}</p>}
    {toast&&<p role="status" className="notice">{toast}</p>}
    {!studio&&!error&&<p className="empty">正在读取内容…</p>}
    {studio&&<>
      <div className="studio-grid">
        <section className="sheet config">
          <h2>创作设置</h2>
          <label>产品与型号<input type="search" value={filter} className="form-input" onChange={e=>setFilter(e.target.value)} placeholder="按型号或名称查找" disabled={busy}/></label>
          <select className="form-input" aria-label="选择产品" value={id} disabled={busy} onChange={e=>{if(reset()){setId(Number(e.target.value));setFilter('')}}}>
            {product&&!products.some(p=>p.id===id)&&<option value={id}>当前 · {product.model_number}</option>}
            {products.map(p=><option key={p.id} value={p.id}>{productLabel(p.model_number||p.sku,p.product_name)}</option>)}
          </select>
          {filter&&<div className="product-options">{products.length?products.slice(0,5).map(p=><button key={p.id} disabled={busy} onClick={()=>{if(reset()){setId(p.id);setFilter('')}}}>{productLabel(p.model_number,p.product_name)}</button>):<small>未找到型号</small>}</div>}
          <fieldset disabled={busy}><legend>内容类型</legend><div className="format-grid">{(Object.keys(formats) as Format[]).map(k=><button key={k} aria-pressed={k===format} onClick={()=>{if(reset())setFormat(k)}}>{formats[k]}</button>)}</div></fieldset>
          <label>输出语言<select value={lang} className="form-input" disabled={busy} onChange={e=>{if(reset())setLang(e.target.value)}}><option value="en">英文</option><option value="zh">简体中文</option></select></label>
          {studio.can_write?<button className="action primary full" disabled={busy||!product||!!edit||latest?.status==='REVIEWING'} onClick={()=>mutate(()=>desk.generate(id,format,lang,latest?.version||0),'草稿已保存，可编辑或提交审核。')}><Sparkles size={16}/>{busy?'处理中…':latest?'生成新版本':'生成草稿'}</button>:<p className="dim">当前角色可查看内容，生成和审核需销售经理或管理员操作。</p>}
          <p className="hint">根据当前产品资料制作草稿。价格、交期等商务条款需另行核实。</p>
          {product&&<Link className="text-link" to={'/knowledge?q='+encodeURIComponent(product.model_number||product.sku)}><BookOpen size={15}/>核对产品资料<ArrowRight size={14}/></Link>}
        </section>
        <section className="sheet editor">
          <div className="sheet-head"><h2>{formats[format]}</h2>{row&&<span className={'chip '+(row.status==='APPROVED'?'mint':'blue')}>{states[row.status]} · v{row.version}</span>}</div>
          <p className="editor-product">{product?.product_name||'尚未选择产品'}　{lang==='en'?'EN':'中文'}</p>
          {row?<div className="editor-body">
            {edit?<><input aria-label="文案标题" className="form-input" maxLength={500} value={edit.title} onChange={e=>setEdit({...edit,title:e.target.value})}/>
              <textarea aria-label="营销正文" className="form-input" rows={9} maxLength={50000} value={edit.content} onChange={e=>setEdit({...edit,content:e.target.value})}/></>:<><h3>{row.title}</h3><p className="body-copy">{row.content}</p></>}
            {row.safety_warnings.length>0&&<div className="problem">请先核对 {row.safety_warnings.map(w=>warnings[w]||w).join('、')}</div>}
            {row.review_note&&<div className="notice">审核意见　{row.review_note}</div>}
            <details className="refs"><summary>来源记录 · {row.source_references.length}</summary>
              {row.source_references.map((ref,i)=><Reference key={i} item={ref}/>)}
            </details>
            {row.submit_hint&&row.is_latest&&studio.can_write&&<p className="notice">{row.submit_hint}</p>}
            {row.can_review&&<textarea aria-label="审核意见" placeholder="填写审核意见，退回时必填" className="form-input" rows={2} maxLength={1000} value={note} onChange={e=>setNote(e.target.value)}/>}
            {row.status==='REVIEWING'&&!row.can_review&&row.is_latest&&<p className="notice">已送审，等待另一位有审批权限的同事复核。</p>}
            {!row.is_latest&&<p className="dim">正在查看历史版本。<button className="text-link" onClick={()=>view(latest)}>回到最新版</button></p>}
            <div className="group-actions">
              {edit?<><button className="action primary" disabled={busy||!dirty||!edit.title.trim()||!edit.content.trim()} onClick={()=>mutate(()=>desk.version(row,edit.title,edit.content),'已另存为新版本，原有记录保留。')}><Save size={15}/>保存新版本</button><button className="action" onClick={reset} disabled={busy}>取消</button></>:<>
                {row.can_edit&&<button className="action" disabled={busy} onClick={()=>setEdit({title:row.title,content:row.content})}><FilePenLine size={15}/>编辑</button>}
                {row.can_submit&&<button disabled={busy} className="action primary" onClick={()=>mutate(()=>desk.submit(row),'已提交人工审核。')}><ShieldCheck size={16}/>提交审核</button>}
                {row.can_review&&<>
                  <button className="action" disabled={busy||!note.trim()} onClick={()=>mutate(()=>desk.review(row,'RETURNED',note),'已退回修改。')}>退回修改</button>
                  <button className="action primary" disabled={busy} onClick={()=>mutate(()=>desk.review(row,'APPROVED',note),'已批准本版本，未对外发布。')}><Check size={15}/>批准本版</button>
                </>}
                {row.status==='APPROVED'&&row.is_latest&&<button className="action" onClick={()=>navigator.clipboard.writeText(row.content).then(()=>setToast('已复制正文')).catch(()=>setError('无法复制，请手动选择正文'))}><Clipboard size={15}/>复制正文</button>}
              </>}
            </div>
            {series.length>1&&<div className="versions"><History size={15}/>{series.map(d=><button disabled={busy} aria-pressed={d.id===row.id} key={d.id} onClick={()=>view(d)}>v{d.version}</button>)}</div>}
          </div>:<div className="editor-blank"><FilePenLine size={32}/><strong>尚未生成{formats[format]}</strong><p>{studio.can_write?'选好型号和语言后，点击「生成草稿」。':'切换型号，或从内容库查看已有文案。'}</p></div>}
        </section>
      </div>
      <section className="sheet">
        <header className="sheet-head"><h2>内容库 · {studio.stats.latest}</h2><span className="dim">每项显示最新版本</span></header>
        <div className="switcher wrap">{['','DRAFT','REVIEWING','APPROVED','RETURNED'].map(k=><button key={k} aria-pressed={status===k} onClick={()=>setStatus(k)}>{k?states[k as State]:'全部'} {k?studio.stats[k as State]:studio.stats.latest}</button>)}</div>
        {saved.length?saved.map(d=><button className="desk-line" disabled={busy} key={d.id} onClick={()=>view(d)}><div className="item-main"><strong>{d.title}</strong><small>{d.model_number} · {formats[d.content_type]} · v{d.version} · {moment(d.updated_at).toLocaleDateString('zh-CN')}</small></div><span className="chip">{states[d.status]}</span><ChevronRight size={16}/></button>):<p className="empty">这个分类下还没有内容</p>}
      </section>
    </>}
  </div>
}
