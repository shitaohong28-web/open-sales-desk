import {useEffect, useState} from 'react'
import {Link, useSearchParams} from 'react-router-dom'
import {BookOpenCheck, FolderSearch, Search, UploadCloud} from 'lucide-react'
import {api} from '../api'
import {useAuth} from '../auth/AuthContext'
import type {KnowledgeDocument} from '../types'
import {desk, kind, prettyError, type Evidence, type Overview} from '../workspace/service'

export default function KnowledgeHub() {
  const [params] = useSearchParams()
  const [text, setText] = useState(params.get('q') || '')
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [info, setInfo] = useState<Overview>()
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
  const [results, setResults] = useState<Evidence[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const {hasPermission} = useAuth()
  const manage = hasPermission('KNOWLEDGE_MANAGE')

  async function refresh() {
    const [overview, files] = await Promise.all([
      desk.overview(),
      manage ? api.knowledgeDocuments() : Promise.resolve([]),
    ])
    setInfo(overview)
    setDocuments(files)
    setCategory(value => overview.categories.some(c => c.category === value) ? value : '')
  }

  async function run(value: string, group: string) {
    if (!value.trim()) return
    setBusy(true)
    setError('')
    setResults([])
    setQuery(value.trim())
    try {
      const response = await desk.knowledge(value.trim(), group)
      setResults(response.results)
    } catch (e) {
      setError(prettyError(e))
    } finally {
      setBusy(false)
    }
  }

  async function change(action: () => Promise<KnowledgeDocument>) {
    setBusy(true)
    setError('')
    setNotice('')
    setResults([])
    setQuery('')
    try {
      const document = await action()
      setNotice(document.name + (document.is_active ? ' 已启用' : ' 已停用，核对内容后可启用'))
      await refresh()
    } catch (e) {
      setError(prettyError(e))
      setInfo(undefined)
      setDocuments([])
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    refresh().catch(e => setError(prettyError(e)))
    if (text) void run(text, '')
  }, [manage])

  return <div className="stack">
    <header className="pageheading">
      <div>
        <h1 className="page-title">知识中心</h1>
        <p className="page-subtitle">检索已启用的本地资料，核对回复引用。</p>
      </div>
      {manage && <Link className="action" to="/documents">管理文档和片段</Link>}
    </header>
    {error && <p role="alert" className="problem">{error}
      <button className="text-link" disabled={busy} onClick={() => {
        setError('')
        refresh().catch(e => setError(prettyError(e)))
      }}>重新加载</button>
    </p>}
    {notice && <p role="status">{notice}</p>}
    {manage && <section className="sheet">
      <div className="sheet-head">
        <h2><UploadCloud size={19}/>资料上传</h2>
        <label className="action primary">
          {busy ? '处理中…' : '选择文件'}
          <input type="file" className="hidden" accept=".pdf,.docx,.xlsx,.txt" disabled={busy}
            onChange={event => {
              const file = event.target.files?.[0]
              event.target.value = ''
              if (file) void change(() => api.uploadKnowledge(file))
            }}/>
        </label>
      </div>
      <p className="footnote">支持 PDF、DOCX、XLSX、TXT。上传后先核对内容，再启用。停用后新检索和回复引用立即失效。</p>
      {documents.map(document => <div className="cat-line" key={document.id}>
        <details>
          <summary>{document.name}</summary>
          <p>{document.content_preview || '暂无可预览内容'}</p>
        </details>
        <span>{document.chunks_count} 个片段</span>
        <span>{document.processing_status !== 'PROCESSED' ? '未完成处理' : document.is_active ? '已启用' : '已停用'}</span>
        <button className="action" disabled={busy || (!document.is_active &&
          (document.processing_status !== 'PROCESSED' || !document.chunks_count))}
          onClick={() => void change(() => api.updateKnowledgeDocument(document.id, !document.is_active))}>
          {document.is_active ? '停用' : '启用'}
        </button>
      </div>)}
    </section>}
    <section className="sheet search-evidence">
      <div className="sheet-head">
        <h2><BookOpenCheck size={19}/>本地检索</h2>
        {info && <span className="dim">{info.statuses.approved} 份可用资料 · {info.chunks} 个可用片段</span>}
      </div>
      <form onSubmit={e => {e.preventDefault(); void run(text, category)}}>
        <input className="form-input" aria-label="检索关键字" value={text} maxLength={2000}
          onChange={e => setText(e.target.value)} disabled={busy} placeholder="输入关键词、产品名称或型号"/>
        <select aria-label="资料类型" className="form-input" disabled={busy} value={category}
          onChange={e => {setCategory(e.target.value); setQuery(''); setResults([])}}>
          <option value="">全部分类</option>
          {info?.categories.map(c => <option key={c.category} value={c.category}>
            {kind[c.category] || c.category} · {c.chunks} 个片段
          </option>)}
        </select>
        <button className="action primary" disabled={!text.trim() || busy}>
          <Search size={15}/>{busy ? '处理中…' : '检索'}
        </button>
      </form>
    </section>
    {query && !busy && !error && <section className="sheet">
      <header className="sheet-head">
        <h2>检索结果 · {results.length}</h2>
        <button className="text-link" onClick={() => {setQuery(''); setText(''); setResults([])}}>清除结果</button>
      </header>
      {!results.length && <div className="empty"><FolderSearch size={22}/>未找到可用片段，请换个关键词或检查资料状态。</div>}
      {results.map(result => <article className="evidence" key={result.provenance.shared_chunk_id}>
        <div className="line-title"><h3>{result.document_name}</h3>
          <span className="chip mint">{kind[result.category] || result.category}</span>
        </div>
        <p>{result.content}</p>
        <details>
          <summary>文档 #{result.provenance.shared_document_id} · 片段 #{result.provenance.shared_chunk_id}</summary>
          <div>文档文本指纹 <code>{result.provenance.source_sha256}</code></div>
          <div>片段指纹 <code>{result.provenance.content_sha256}</code></div>
        </details>
      </article>)}
    </section>}
  </div>
}
