import { Eye, FileSpreadsheet, FileText, Loader2, Search, UploadCloud, X } from 'lucide-react'
import { FormEvent, useEffect, useState } from 'react'
import { api } from '../api'
import type { KnowledgeChunk, KnowledgeDocument, KnowledgeSearchResult } from '../types'

export default function KnowledgeBase() {
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
  const [results, setResults] = useState<KnowledgeSearchResult[]>([])
  const [query, setQuery] = useState('')
  const [chunks, setChunks] = useState<KnowledgeChunk[]>([])
  const [selected, setSelected] = useState<KnowledgeDocument>()
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [searching, setSearching] = useState(false)
  const [message, setMessage] = useState('')

  const load = async () => {
    setLoading(true)
    try { setDocuments(await api.knowledgeDocuments()) }
    catch (reason) { setMessage(reason instanceof Error ? reason.message : '知识文档加载失败') }
    finally { setLoading(false) }
  }

  useEffect(() => { void load() }, [])

  const upload = async (file?: File) => {
    if (!file) return
    setUploading(true); setMessage('')
    try {
      const document = await api.uploadKnowledge(file)
      setMessage(`${document.name} 已完成上传、解析和索引。`)
      await load()
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : '上传或解析失败') }
    finally { setUploading(false) }
  }

  const search = async (event: FormEvent) => {
    event.preventDefault()
    if (!query.trim()) return
    setSearching(true); setMessage('')
    try { setResults(await api.searchKnowledge(query.trim())) }
    catch (reason) { setMessage(reason instanceof Error ? reason.message : '知识搜索失败') }
    finally { setSearching(false) }
  }

  const view = async (document: KnowledgeDocument) => {
    setSelected(document); setChunks([]); setMessage('')
    try { setChunks(await api.knowledgeChunks(document.id)) }
    catch (reason) { setMessage(reason instanceof Error ? reason.message : '知识内容加载失败') }
  }

  return <section className="space-y-7">
    <div><h1 className="page-title">公司知识库</h1><p className="page-subtitle">上传公司和产品资料，为询盘分析、产品匹配和 AI 回复提供可信依据。</p></div>
    {message && <p className="rounded-xl bg-brand-50 p-4 text-sm text-brand-700">{message}</p>}
    <div className="grid gap-6 xl:grid-cols-[0.8fr_1.2fr]">
      <label className="card flex min-h-56 cursor-pointer flex-col items-center justify-center border-2 border-dashed p-8 text-center hover:border-brand-500 hover:bg-brand-50/40">
        {uploading ? <Loader2 className="animate-spin text-brand-600" size={40} /> : <UploadCloud className="text-brand-600" size={40} />}
        <p className="mt-4 font-semibold">{uploading ? '正在解析并建立索引…' : '点击选择公司或产品资料'}</p><p className="mt-2 text-sm text-slate-400">支持 PDF、DOCX、TXT、XLSX，最大 10MB</p>
        <input type="file" accept=".pdf,.docx,.txt,.xlsx" className="hidden" disabled={uploading} onChange={event => void upload(event.target.files?.[0])} />
      </label>
      <div className="card p-6"><h2 className="font-semibold">知识搜索</h2><form onSubmit={search} className="mt-4 flex gap-3"><div className="relative flex-1"><Search className="absolute left-3 top-3 text-slate-400" size={18} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="例如：Logo定制、MOQ、包装方式" className="w-full rounded-xl border border-slate-200 py-2.5 pl-10 pr-4 text-sm outline-none focus:border-brand-500" /></div><button className="btn-primary" disabled={searching || !query.trim()}>{searching && <Loader2 className="animate-spin" size={17} />}搜索</button></form><div className="mt-4 max-h-64 space-y-3 overflow-y-auto">{results.map(result => <article key={result.chunk_id} className="rounded-xl bg-slate-50 p-4"><div className="flex justify-between gap-3"><p className="text-sm font-medium">{result.document_name}</p><span className="text-xs text-brand-600">相关度 {result.score}</span></div><p className="mt-2 text-xs leading-5 text-slate-600">{result.content}</p></article>)}{query && !searching && results.length === 0 && <p className="py-8 text-center text-sm text-slate-400">暂无相关知识</p>}</div></div>
    </div>
    <div><div className="flex items-center justify-between"><h2 className="font-semibold">已上传资料</h2><span className="text-xs text-slate-400">{documents.length} 个文件</span></div><div className="mt-4 grid gap-4 md:grid-cols-2">{loading ? <div className="col-span-full grid min-h-40 place-items-center"><Loader2 className="animate-spin text-slate-400" /></div> : documents.length === 0 ? <div className="card col-span-full grid min-h-40 place-items-center text-sm text-slate-400">尚未上传公司资料</div> : documents.map(document => <article key={document.id} className="card flex items-start gap-4 p-5"><span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600">{document.file_type === 'XLSX' ? <FileSpreadsheet /> : <FileText />}</span><div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{document.name}</p><p className="mt-1 text-xs text-slate-400">{document.file_type} · {document.chunks_count} 个知识片段 · 索引 {document.embedding_status}</p>{document.content_preview && <p className="mt-3 line-clamp-2 text-xs leading-5 text-slate-500">{document.content_preview}</p>}<button className="btn-secondary mt-3" onClick={() => void view(document)}><Eye size={16} />查看内容</button></div></article>)}</div></div>
    {selected && <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4"><div className="max-h-[85vh] w-full max-w-3xl overflow-hidden rounded-2xl bg-white shadow-2xl"><div className="flex items-center justify-between border-b p-5"><div><h2 className="font-semibold">{selected.name}</h2><p className="text-xs text-slate-400">{selected.chunks_count} 个知识片段</p></div><button onClick={() => setSelected(undefined)}><X /></button></div><div className="max-h-[70vh] space-y-3 overflow-y-auto p-5">{chunks.length === 0 ? <p className="py-12 text-center text-slate-400">暂无知识片段</p> : chunks.map(chunk => <article key={chunk.id} className="rounded-xl bg-slate-50 p-4"><p className="text-xs font-semibold text-slate-400">片段 {chunk.chunk_index + 1}</p><p className="mt-2 whitespace-pre-wrap text-sm leading-6">{chunk.content}</p></article>)}</div></div></div>}
  </section>
}
