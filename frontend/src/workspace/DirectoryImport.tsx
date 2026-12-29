import { useRef, useState } from 'react'
import { Download, Upload, X } from 'lucide-react'
import { request } from '../api'
import './directory.css'

type Kind = 'customers' | 'products'
type Preview = {
  rows: { row: number; data: Record<string, string>; error: string }[]
  valid: number
  preview_token: string
}

const fields = {
  customers: { company_name: '公司名称', contact_name: '联系人', email: '邮箱', country: '国家', status: '状态' },
  products: {
    product_name: '产品名称', model_number: '型号', category: '分类', material: '材质',
    size: '尺寸', surface_finish: '表面处理', moq: '起订量', packaging: '包装',
    oem_odm: 'OEM/ODM', description: '描述', keywords: '关键词', image_url: '图片地址',
  },
}

export default function DirectoryImport({ kind, onDone }: { kind: Kind; onDone: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [file, setFile] = useState<File>()
  const [preview, setPreview] = useState<Preview>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const title = kind === 'customers' ? '客户' : '产品'
  const labels: Record<string, string> = fields[kind]

  function download() {
    const csv = '\uFEFF' + Object.values(labels).join(',') + '\r\n'
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = title + '导入模板.csv'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  async function run(confirm: boolean) {
    if (!file || busy || (confirm && !preview)) return
    setError('')
    setMessage('')
    setBusy(true)
    const body = new FormData()
    body.append('file', file)
    const path = '/workspace/directory/' + kind
    try {
      if (confirm && preview) {
        body.append('preview_token', preview.preview_token)
        const result = await request<{ imported: number; skipped: number }>(path + '/confirm', { method: 'POST', body })
        setMessage('已新增 ' + result.imported + ' 条，跳过 ' + result.skipped + ' 条。')
        setFile(undefined)
        setPreview(undefined)
        onDone()
      } else {
        setPreview(await request<Preview>(path + '/preview', { method: 'POST', body }))
      }
    } catch (reason) {
      setPreview(undefined)
      setError(reason instanceof Error ? reason.message : '处理失败，请重新预览。')
    } finally {
      setBusy(false)
    }
  }

  return <>
    <button className="action" onClick={() => dialog.current?.showModal()}><Upload size={16} />导入表格</button>
    <dialog className="sheet directory-dialog" ref={dialog} aria-label={'导入' + title}
      onCancel={event => { if (busy) event.preventDefault() }}
      onClose={() => { setFile(undefined); setPreview(undefined); setError(''); setMessage('') }}>
      <div className="sheet-head">
        <h2>导入{title}</h2>
        <button className="iconbtn" aria-label="关闭" disabled={busy} onClick={() => dialog.current?.close()}><X size={18} /></button>
      </div>
      <p className="dim">支持 UTF-8 CSV 或 XLSX，最多 2 MB、1000 条。只新增有效记录，重复项会跳过。</p>
      <p className="dim">必填列 {kind === 'customers' ? '公司名称、联系人、邮箱、国家' : '产品名称、型号'}</p>
      <div className="group-actions">
        <button className="action" onClick={download}><Download size={16} />下载空白模板</button>
        <input type="file" aria-label="选择表格" key={message || 'file'} accept=".csv,.xlsx" disabled={busy}
          onChange={event => {
            setFile(event.target.files?.[0])
            setPreview(undefined)
            setError('')
            setMessage('')
          }} />
        <button className="action" disabled={busy || !file} onClick={() => run(false)}>预览</button>
      </div>
      {error && <p className="problem" role="alert">{error}</p>}
      {message && <p role="status" className="notice">{message}</p>}
      {busy && <p role="status">正在处理表格…</p>}
      {preview && <>
        <div className="directory-rows" tabIndex={0} aria-label="导入预览">
          {preview.rows.map(row => <article key={row.row}>
            <strong>第 {row.row} 行</strong>
            <div>{Object.entries(row.data).filter(([,value]) => value).map(([key, value]) =>
              <span key={key}>{labels[key]} {value}</span>)}</div>
            {row.error ? <span className="problem">{row.error}</span> : <span>可导入</span>}
          </article>)}
        </div>
        <div className="sheet-head">
          <span>可新增 {preview.valid} 条，跳过 {preview.rows.length - preview.valid} 条</span>
          <button className="action primary" disabled={busy || !preview.valid} onClick={() => run(true)}>确认导入</button>
        </div>
      </>}
    </dialog>
  </>
}
