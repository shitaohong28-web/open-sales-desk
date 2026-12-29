import { BookOpen, Loader2, Plus, Sparkles, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth/AuthContext'
import type { Product, ProductCompleteness, ProductFAQ, ProductKnowledgeProfile } from '../types'

export default function ProductKnowledgeCenter() {
  const { user } = useAuth()
  const canManage = user?.role === 'ADMIN' || user?.role === 'SALES_MANAGER'
  const [products, setProducts] = useState<Product[]>([])
  const [scores, setScores] = useState<ProductCompleteness[]>([])
  const [selected, setSelected] = useState<number>()
  const [profile, setProfile] = useState<ProductKnowledgeProfile>()
  const [faqs, setFaqs] = useState<ProductFAQ[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true); setError('')
    try {
      const [items, completeness] = await Promise.all([api.products(), api.productCompleteness()])
      setProducts(items); setScores(completeness); if (!selected && items.length) setSelected(items[0].id)
    } catch (caught) { setError(caught instanceof Error ? caught.message : '加载失败') }
    finally { setLoading(false) }
  }
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!selected) return
    void Promise.all([api.productKnowledge(selected).catch(e => { if (e instanceof ApiError && e.status === 404) return undefined; throw e }), api.productFaqs(selected)])
      .then(([knowledge, rows]) => { setProfile(knowledge); setFaqs(rows) })
      .catch(e => setError(e instanceof Error ? e.message : '知识加载失败'))
  }, [selected])

  const generate = async () => {
    if (!selected) return
    setLoading(true); setError('')
    try { setProfile(await api.generateProductKnowledge(selected)); setFaqs(await api.productFaqs(selected)); setScores(await api.productCompleteness()) }
    catch (e) { setError(e instanceof Error ? e.message : '生成失败') }
    finally { setLoading(false) }
  }
  const edit = async () => {
    if (!selected || !profile) return
    const summary = window.prompt('编辑产品知识简介', profile.summary)
    if (summary == null) return
    try { setProfile(await api.updateProductKnowledge(selected, { summary })) } catch (e) { setError(e instanceof Error ? e.message : '保存失败') }
  }
  const addFaq = async () => {
    if (!selected) return
    const question = window.prompt('FAQ问题'); if (!question) return
    const answer = window.prompt('FAQ答案'); if (!answer) return
    try { await api.createProductFaq(selected, {question, answer, category:'GENERAL'}); setFaqs(await api.productFaqs(selected)) } catch (e) { setError(e instanceof Error ? e.message : 'FAQ保存失败') }
  }
  const removeFaq = async (id:number) => { if (!window.confirm('确定删除该FAQ？')) return; await api.deleteProductFaq(id); if (selected) setFaqs(await api.productFaqs(selected)) }
  const score = scores.find(item => item.product_id === selected)

  return <section className="space-y-6">
    <div><h1 className="page-title">Product Knowledge Center</h1><p className="page-subtitle">结构化产品事实、销售知识、FAQ与来源治理</p></div>
    {error && <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}
    <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
      <aside className="card max-h-[720px] overflow-y-auto p-3">{products.map(product => { const item=scores.find(x=>x.product_id===product.id); return <button className={`mb-2 w-full rounded-xl p-3 text-left ${selected===product.id?'bg-brand-50 text-brand-800':'hover:bg-slate-50'}`} onClick={()=>setSelected(product.id)} key={product.id}><strong>{product.product_name}</strong><p className="text-xs text-slate-400">{product.model_number} · Knowledge {item?.score ?? 0}%</p></button> })}</aside>
      <main className="space-y-5">
        <div className="card p-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-sm text-slate-400">知识完整度</p><p className="text-3xl font-bold">{score?.score ?? 0}%</p><p className="text-xs text-slate-400">缺少：{score?.missing_fields.join(', ') || '无'}</p></div>{canManage && <button className="btn-primary" onClick={()=>void generate()} disabled={loading}>{loading?<Loader2 className="animate-spin" size={16}/>:<Sparkles size={16}/>}整理产品资料</button>}</div></div>
        <div className="card p-5"><div className="flex justify-between"><h2 className="flex items-center gap-2 font-semibold"><BookOpen size={18}/>产品画像</h2>{canManage&&profile&&<button className="btn-secondary" onClick={()=>void edit()}>编辑简介</button>}</div>{profile?<div className="mt-4 space-y-4 text-sm"><p>{profile.summary}</p><List title="卖点" values={profile.selling_points}/><List title="应用场景" values={profile.applications}/><List title="目标市场" values={profile.target_markets}/><List title="客户类型" values={profile.customer_types}/><p className="text-slate-500">销售备注：{profile.sales_notes}</p><details><summary className="cursor-pointer text-slate-500">来源（{profile.source_references.length}）</summary><pre className="mt-2 overflow-auto rounded-lg bg-slate-50 p-3 text-xs">{JSON.stringify(profile.source_references,null,2)}</pre></details></div>:<p className="mt-5 text-sm text-slate-400">尚未生成产品知识画像</p>}</div>
        <div className="card p-5"><div className="flex justify-between"><h2 className="font-semibold">FAQ（{faqs.length}）</h2>{canManage&&<button className="btn-secondary" onClick={()=>void addFaq()}><Plus size={16}/>新增FAQ</button>}</div><div className="mt-4 space-y-3">{faqs.map(faq=><article className="rounded-xl border border-slate-100 p-4" key={faq.id}><div className="flex justify-between gap-3"><div><strong>{faq.question}</strong><p className="mt-2 text-sm text-slate-600">{faq.answer}</p><p className="mt-2 text-xs text-slate-400">{faq.category} · {faq.source_type}</p></div>{canManage&&<button className="text-rose-500" onClick={()=>void removeFaq(faq.id)}><Trash2 size={16}/></button>}</div></article>)}</div></div>
      </main>
    </div>
  </section>
}

function List({title,values}:{title:string;values:string[]}) { return <div><h3 className="font-medium text-slate-700">{title}</h3>{values.length?<ul className="mt-1 list-disc pl-5 text-slate-600">{values.map(v=><li key={v}>{v}</li>)}</ul>:<p className="text-slate-400">暂无有依据的内容</p>}</div> }
