import { BarChart3, Globe2, Loader2, Search, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from '../api'
import type { CountryProducts, ProductRecommendation, ProductSalesMetric } from '../types'

export default function ProductIntelligence() {
  const [hot, setHot] = useState<ProductSalesMetric[]>([])
  const [countries, setCountries] = useState<CountryProducts[]>([])
  const [recommendations, setRecommendations] = useState<ProductRecommendation[]>([])
  const [inquiryId, setInquiryId] = useState('')
  const [loading, setLoading] = useState(true)
  const [recommending, setRecommending] = useState(false)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true); setError('')
    try {
      const [products, markets] = await Promise.all([api.hotProducts(), api.countryProducts()])
      setHot(products); setCountries(markets)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '产品智能数据加载失败')
    } finally { setLoading(false) }
  }

  useEffect(() => { void load() }, [])

  const recommend = async () => {
    const id = Number(inquiryId)
    if (!Number.isInteger(id) || id < 1) { setError('请输入有效的询盘 ID'); return }
    setRecommending(true); setError('')
    try { setRecommendations(await api.recommendProducts(id)) }
    catch (caught) { setError(caught instanceof Error ? caught.message : '推荐计算失败') }
    finally { setRecommending(false) }
  }

  return <section className="space-y-6">
    <div className="flex items-end justify-between gap-3">
      <div><h1 className="page-title">Product Intelligence</h1><p className="page-subtitle">基于授权范围内销售数据的只读规则分析，不调用真实 AI</p></div>
      <button className="btn-secondary" onClick={() => void load()} disabled={loading}>{loading ? '加载中' : '刷新'}</button>
    </div>
    {error && <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}
    <Panel title="产品热度排行" icon={BarChart3}>
      <Table headers={['产品','型号','分类','询盘','匹配','成交','转化率']} rows={hot.map(x => [x.product_name,x.model_number,x.category,x.inquiry_count,x.match_count,x.won_count,`${x.conversion_rate.toFixed(1)}%`])}/>
    </Panel>
    <Panel title="国家市场分析" icon={Globe2}>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{countries.map(row => <article className="rounded-xl border border-slate-100 p-4" key={row.country}><h3 className="font-semibold text-slate-800">{row.country}</h3><div className="mt-3 space-y-2">{row.products.slice(0,5).map(product => <div className="flex justify-between gap-3 text-sm" key={product.product_id}><span>{product.product_name} <span className="text-slate-400">{product.model_number}</span></span><strong>{product.inquiry_count}</strong></div>)}</div></article>)}</div>
      {!countries.length && <p className="py-5 text-center text-sm text-slate-400">暂无国家产品数据</p>}
    </Panel>
    <Panel title="规则产品推荐测试" icon={Sparkles}>
      <div className="flex max-w-lg gap-2"><input className="input" inputMode="numeric" value={inquiryId} onChange={e => setInquiryId(e.target.value)} placeholder="输入询盘 ID"/><button className="btn-primary inline-flex items-center gap-2" onClick={() => void recommend()} disabled={recommending}>{recommending ? <Loader2 size={16} className="animate-spin"/> : <Search size={16}/>}推荐</button></div>
      <div className="mt-5 space-y-3">{recommendations.map((item,index) => <article className="rounded-xl border border-slate-100 p-4" key={item.product_id}><div className="flex items-start justify-between"><div><strong>#{index + 1} {item.product_name}</strong><p className="text-xs text-slate-400">{item.model_number}</p></div><span className="rounded-full bg-brand-50 px-3 py-1 text-sm font-semibold text-brand-700">{item.score.toFixed(1)}</span></div><ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-600">{item.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul></article>)}</div>
    </Panel>
  </section>
}

function Panel({title, icon: Icon, children}: {title:string; icon: typeof BarChart3; children: ReactNode}) {
  return <section className="card p-5"><h2 className="flex items-center gap-2 font-semibold text-slate-800"><Icon size={18}/>{title}</h2><div className="mt-4">{children}</div></section>
}

function Table({headers, rows}: {headers:string[]; rows:Array<Array<string|number>>}) {
  return <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr className="text-slate-400">{headers.map(x => <th className="pb-2 pr-4 font-medium" key={x}>{x}</th>)}</tr></thead><tbody>{rows.map((row,i) => <tr className="border-t border-slate-100" key={i}>{row.map((x,j) => <td className="py-2 pr-4" key={j}>{x}</td>)}</tr>)}</tbody></table>{!rows.length && <p className="py-6 text-center text-sm text-slate-400">暂无数据</p>}</div>
}
