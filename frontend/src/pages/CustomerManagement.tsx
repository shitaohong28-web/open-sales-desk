import {Link,useSearchParams} from 'react-router-dom'
import { Pencil, Plus, Search, Users } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api, request } from '../api'
import { useAuth } from '../auth/AuthContext'
import DirectoryImport from '../workspace/DirectoryImport'
import type { Customer } from '../types'

export default function CustomerManagement() {
  const { hasRole } = useAuth()
  const dialog = useRef<HTMLDialogElement>(null)
  const [editing, setEditing] = useState<Customer>()
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  const [customers, setCustomers] = useState<Customer[]>([])
  const [query, setQuery] = useState('')
  const [error, setError] = useState('')
  const load = useCallback(() => {
    setError('')
    api.customers().then(setCustomers).catch(() => setError('无法加载客户数据，请启动后端服务。'))
  }, [])
  useEffect(load, [load])
  function open(customer?: Customer) {
    setEditing(customer)
    setFormError('')
    dialog.current?.querySelector('form')?.reset()
    dialog.current?.showModal()
  }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return
    setSaving(true)
    setFormError('')
    const payload = Object.fromEntries(new FormData(event.currentTarget))
    try {
      await request(editing ? '/customers/' + editing.id : '/workspace/directory/customers', {
        method: editing ? 'PATCH' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      dialog.current?.close()
      load()
    } catch (reason) {
      setFormError(reason instanceof Error ? reason.message : '保存失败，请核对客户资料。')
    } finally {
      setSaving(false)
    }
  }
  const [params]=useSearchParams()
  const id=Number(params.get('customer'))
  const filtered=useMemo(()=>customers.filter(c=>(!id||id===c.id)&&[c.company_name,c.contact_name,c.country,c.email].join(' ').toLowerCase().includes(query.trim().toLowerCase())),[customers,query,id])
  return <div className="stack">
    <header className="pageheading"><div><h1 className="page-title">客户</h1><p className="page-subtitle">按公司或联系人查找客户，查看往来询盘。</p></div>
      <div className="group-actions">
        {id>0&&<Link to="/customers" className="action">查看全部客户</Link>}
        {hasRole('ADMIN')&&<DirectoryImport kind="customers" onDone={load} />}
        {hasRole('ADMIN','SALES_MANAGER')&&<button className="action primary" onClick={()=>open()}><Plus size={16}/>新增客户</button>}
      </div></header>
    <section className="sheet">
      <div className="list-tools"><label><Search size={17}/><input type="search" placeholder="搜索公司、联系人、国家或邮箱" value={query} onChange={e=>setQuery(e.target.value)}/></label><span className="dim">{filtered.length} 位客户</span></div>
      {error&&<p className="problem" role="alert">{error}</p>}
      {filtered.map((c,i)=><article key={c.id} className="catalog-row">
        <span className={'stamp stamp-'+(i%4)}><Users size={17}/></span>
        <div className="item-main"><strong>{c.company_name||c.contact_name||'未填写公司名'}</strong>
        <p>{[c.contact_name,c.country,c.email].filter(Boolean).join(' · ')}</p><small>{({ACTIVE:'正常',INACTIVE:'暂停联系',LEAD:'潜在客户',PROSPECT:'意向客户',NEGOTIATING:'洽谈中',WON:'已成交',FOLLOW_UP:'待跟进'} as Record<string,string>)[c.status]||c.status}　{c.last_contact_at?'最近来询 '+c.last_contact_at:'暂无询盘记录'}</small></div>
        <div className="row-tools"><Link className="text-link" to={'/inquiries?customer='+c.id}>往来询盘</Link>
          <Link className="action" to={'/inquiries?new=1&customer='+c.id}>新建询盘</Link>
          <button className="iconbtn" onClick={()=>open(c)} aria-label={'编辑 '+c.company_name}><Pencil size={15}/></button></div>
      </article>)}
      {!filtered.length&&!error&&<div className="empty">暂无匹配的客户</div>}
    </section>
    <dialog ref={dialog} className="sheet directory-dialog" aria-label={editing ? '编辑客户' : '新增客户'}
      onCancel={event => { if (saving) event.preventDefault() }}>
      <h2>{editing ? '编辑客户' : '新增客户'}</h2>
      <form className="directory-form" onSubmit={save} key={editing?.id ?? 'new'}>
        <label>公司名称<input name="company_name" required maxLength={150} defaultValue={editing?.company_name}/></label>
        <label>联系人<input name="contact_name" required maxLength={100} defaultValue={editing?.contact_name}/></label>
        <label>邮箱<input name="email" type="email" required maxLength={180} defaultValue={editing?.email}/></label>
        <label>国家<input name="country" required maxLength={80} defaultValue={editing?.country}/></label>
        {editing&&<label>状态<input name="status" required maxLength={30} defaultValue={editing.status}/></label>}
        {formError&&<p role="alert" className="problem">{formError}</p>}
        <div className="group-actions">
          <button type="button" className="action" disabled={saving} onClick={()=>dialog.current?.close()}>取消</button>
          <button className="action primary" disabled={saving}>{saving ? '保存中…' : '保存客户'}</button>
        </div>
      </form>
    </dialog>
  </div>
}
