import {productLabel} from '../workspace/service'
import {Link,useSearchParams} from 'react-router-dom'
import {useAuth} from '../auth/AuthContext'
import { FileSpreadsheet, Loader2, Pencil, Plus, Search, Trash2, X } from 'lucide-react'
import DirectoryImport from '../workspace/DirectoryImport'
import { FormEvent, useCallback, useEffect, useState } from 'react'
import { api, request } from '../api'
import type { Product, ProductCompleteness, ProductInput } from '../types'

const emptyProduct: ProductInput = {
  product_name: '',
  model_number: '',
  category: '',
  material: '',
  size: '',
  surface_finish: '',
  moq: '',
  packaging: '',
  oem_odm: '',
  description: '',
  keywords: '',
  image_url: '',
}

export default function ProductManagement() {
  const canManage=useAuth().hasPermission("PRODUCT_MANAGE")
  const [params]=useSearchParams()
  const id=Number(params.get("id"))
  const [products, setProducts] = useState<Product[]>([])
  const [knowledgeScores, setKnowledgeScores] = useState<ProductCompleteness[]>([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [editing, setEditing] = useState<Product>()
  const [form, setForm] = useState<ProductInput>(emptyProduct)
  const [showForm, setShowForm] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const loadProducts = useCallback(async (term = '') => {
    setLoading(true); setError('')
    try {
      const [items, scores] = await Promise.all([api.products(term), api.productCompleteness()])
      setProducts(items); setKnowledgeScores(scores)
    }
    catch { setError('无法加载产品，请确认后端服务已启动。') }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { void loadProducts() }, [loadProducts])

  function openCreate() {
    setEditing(undefined); setForm(emptyProduct); setShowForm(true); setError('')
  }

  function openEdit(product: Product) {
    const { id: _id, created_at: _created, updated_at: _updated, source: _source, external_id: _external, last_synced_at: _synced, ...values } = product
    setEditing(product); setForm(values); setShowForm(true); setError('')
  }

  function updateField(field: keyof ProductInput, value: string) {
    setForm(current => ({ ...current, [field]: value }))
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    setSaving(true); setError('')
    try {
      if (editing) await api.updateProduct(editing.id, form)
      else await request('/workspace/directory/products', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form),
      })
      setShowForm(false)
      setMessage(editing ? '产品更新成功。' : '产品创建成功。')
      await loadProducts()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '保存失败')
    } finally { setSaving(false) }
  }

  async function remove(product: Product) {
    if (!window.confirm(`确定删除 ${product.model_number} · ${product.product_name}？`)) return
    setError('')
    try {
      await api.deleteProduct(product.id)
      setMessage('产品已删除。')
      await loadProducts()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '删除失败')
    }
  }

  const visible=products.filter(p=>(!id||p.id===id)&&[p.product_name,p.model_number,p.category,p.material,p.keywords,p.description].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  return (
    <section className="stack">
      <header className="pageheading">
        <div><h1 className="page-title">产品目录</h1><p className="page-subtitle">按型号查找产品，核对资料或制作营销内容。</p></div>
        <div className="group-actions">
          {id>0&&<Link to="/products" className="action">全部产品</Link>}
          {canManage&&<><DirectoryImport kind="products" onDone={()=>void loadProducts()}/>
          <button className="action primary" onClick={openCreate}><Plus size={16} />新增产品</button></>}
        </div>
      </header>
      <div className="sheet">
        <div className="list-tools">
          <label><Search size={17}/><input type="search" value={search} onChange={event=>setSearch(event.target.value)} placeholder="搜索型号、名称、分类、材质或关键词"/></label>
          <span className="dim">{visible.length} 款产品</span>
        </div>
        {message&&<p role="status" className="notice">{message}</p>}
        {error&&!showForm&&<p role="alert" className="problem">{error}</p>}
        {loading?<div className="empty"><Loader2 className="animate-spin"/></div>:!visible.length?<div className="empty"><FileSpreadsheet size={28}/>没有找到相符的产品</div>:
          visible.map(product=>{
            const score=knowledgeScores.find(item=>item.product_id===product.id)?.score
            return <article key={product.id} className="catalog-row">
              <div className="item-main"><strong>{productLabel(product.model_number,product.product_name)}</strong>
              <small>{[product.source==='website'?'官网同步':'本地资料',product.category,product.material,product.moq?'起订量 '+product.moq:''].filter(Boolean).join(' · ')}</small></div>
              {score!=null&&<span className="score">完整度 {score}%<i><b style={{width:score+'%'}}/></i></span>}
              <div className="row-tools">
                <Link className="text-link" to={'/knowledge?q='+encodeURIComponent(product.model_number||product.product_name)}>查知识</Link>
                <Link className="action" to={'/marketing?product='+product.id}>制作文案</Link>
                {canManage&&<><button className="iconbtn" onClick={()=>openEdit(product)} aria-label={'编辑 '+product.model_number}><Pencil size={15}/></button>
                <button className="iconbtn" onClick={()=>remove(product)} aria-label={'删除 '+product.model_number}><Trash2 size={15}/></button></>}
              </div>
            </article>
          })}
      </div>

      {canManage && showForm && <div className="fixed inset-0 z-50 grid place-items-center overflow-y-auto bg-ink/50 p-4">
        <form className="my-8 w-full max-w-2xl rounded-2xl bg-white p-6 shadow-2xl" onSubmit={save}>
          <div className="flex items-center justify-between"><div><h2 className="text-xl font-bold">{editing ? '编辑产品' : '新增产品'}</h2><p className="mt-1 text-sm text-slate-400">完善产品字段可提升需求匹配效果。</p></div><button type="button" onClick={() => setShowForm(false)}><X /></button></div>
          <div className="mt-6 grid gap-4 md:grid-cols-2">
            <Field label="产品名称 *" value={form.product_name} onChange={value => updateField('product_name', value)} required />
            <Field label="型号 *" value={form.model_number} onChange={value => updateField('model_number', value)} required />
            <Field label="分类" value={form.category} onChange={value => updateField('category', value)} />
            <Field label="材质" value={form.material} onChange={value => updateField('material', value)} />
            <Field label="MOQ" value={form.moq} onChange={value => updateField('moq', value)} />
            <Field label="OEM/ODM" value={form.oem_odm} onChange={value => updateField('oem_odm', value)} />
            <label className="md:col-span-2"><span className="text-sm font-medium">描述</span><textarea className="mt-2 min-h-28 w-full rounded-xl border border-slate-200 p-3 text-sm outline-none focus:border-brand-500" value={form.description} onChange={event => updateField('description', event.target.value)} /></label>
          </div>
          <div className="mt-6 flex justify-end gap-3"><button type="button" className="rounded-xl px-5 py-3 text-sm font-semibold text-slate-500 hover:bg-slate-100" onClick={() => setShowForm(false)}>取消</button><button className="btn-primary" disabled={saving}>{saving && <Loader2 className="animate-spin" size={17} />}{editing ? '保存修改' : '创建产品'}</button></div>
        </form>
      </div>}
    </section>
  )
}

function Field({ label, value, onChange, required = false }: { label: string; value: string; onChange: (value: string) => void; required?: boolean }) {
  return <label><span className="text-sm font-medium">{label}</span><input className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm outline-none focus:border-brand-500" value={value} onChange={event => onChange(event.target.value)} required={required} /></label>
}
