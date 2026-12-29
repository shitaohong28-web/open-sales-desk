import { Bot, FileText, Loader2, Send, UploadCloud, X } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import type { StructuredAnalysisResult } from '../types'

export default function InquiryAnalysis() {
  const [content, setContent] = useState('')
  const [file, setFile] = useState<File>()
  const [result, setResult] = useState<StructuredAnalysisResult>()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function analyze() {
    if (!content.trim()) return setError('请输入客户询盘文本')
    setLoading(true); setError('')
    try { setResult(await api.analyzeInquiry(content)) }
    catch { setError('分析服务暂时不可用，请确认后端已启动。') }
    finally { setLoading(false) }
  }

  return (
    <section>
      <h1 className="page-title">询盘分析</h1><p className="page-subtitle">录入客户询盘，快速提炼需求并生成回复建议。</p>
      <div className="mt-8 grid gap-6 xl:grid-cols-2">
        <div className="card p-6">
          <label className="text-sm font-semibold">客户询盘内容</label>
          <textarea value={content} onChange={e => setContent(e.target.value)} placeholder="例如，请提供 EX-404 的报价、起订量和交期，预计采购 500 件。" className="mt-3 min-h-56 w-full resize-none rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm leading-6 outline-none transition focus:border-brand-500 focus:bg-white focus:ring-4 focus:ring-brand-50" />
          <label className="mt-5 flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed border-slate-200 px-5 py-7 text-center transition hover:border-brand-500 hover:bg-brand-50">
            <UploadCloud className="text-brand-600" /><span className="mt-2 text-sm font-medium">上传询盘附件</span><span className="mt-1 text-xs text-slate-400">PDF、Word、Excel 或图片</span>
            <input type="file" className="hidden" onChange={e => setFile(e.target.files?.[0])} />
          </label>
          {file && <div className="mt-3 flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm"><span className="flex items-center gap-2 truncate"><FileText size={16} />{file.name}</span><button onClick={() => setFile(undefined)}><X size={16} /></button></div>}
          {error && <p className="mt-3 text-sm text-rose-600">{error}</p>}
          <button className="btn-primary mt-5 w-full" onClick={analyze} disabled={loading}>{loading ? <><Loader2 className="animate-spin" size={18} />正在分析</> : <><Send size={18} />AI 结构化分析</>}</button>
        </div>
        <div className="card min-h-[560px] p-6">
          <div className="flex items-center gap-2"><span className="grid h-9 w-9 place-items-center rounded-lg bg-brand-50 text-brand-600"><Bot size={20} /></span><div><h2 className="font-semibold">AI 分析结果</h2><p className="text-xs text-slate-400">从询盘原文提取产品、数量和采购要求</p></div></div>
          {!result ? <div className="grid h-[430px] place-items-center text-center"><div><Bot className="mx-auto text-slate-200" size={58} /><p className="mt-4 text-sm text-slate-400">提交询盘后，分析结果将在这里显示</p></div></div> :
          <div className="mt-6 space-y-5">
            <div className="grid grid-cols-2 gap-3">
              <ResultBox label="客户国家" value={result.customer_country} />
              <ResultBox label="紧急程度" value={result.urgency} />
              <ResultBox label="产品" value={result.product} />
              <ResultBox label="数量" value={result.quantity} />
              <ResultBox label="材质" value={result.material} />
            </div>
            <div><p className="text-xs font-medium uppercase tracking-wider text-slate-400">其他要求</p><div className="mt-2 rounded-xl bg-brand-50 p-4 text-sm text-brand-700">{result.requirements || '未提及'}</div></div>
            <div><p className="text-xs font-medium uppercase tracking-wider text-slate-400">建议回复</p><div className="mt-2 whitespace-pre-wrap rounded-xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">{result.suggested_reply}</div></div>
            <p className="text-right text-xs text-slate-400">请对照原文确认型号、数量及商务条件。</p>
          </div>}
        </div>
      </div>
    </section>
  )
}

function ResultBox({ label, value }: { label: string; value: string }) {
  return <div className="rounded-xl border border-slate-100 p-4"><p className="text-xs text-slate-400">{label}</p><p className="mt-1 font-semibold text-brand-700">{value}</p></div>
}
