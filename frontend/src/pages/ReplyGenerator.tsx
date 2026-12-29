import { Check, Copy, Loader2, Mail, Sparkles } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import type { ProductMatch, ReplyResult, ReplyType } from '../types'

const replyTypes: Array<{ value: ReplyType; label: string }> = [
  { value: 'initial', label: 'Initial Inquiry' },
  { value: 'follow_up', label: 'Follow Up' },
  { value: 'product_introduction', label: 'Product Introduction' },
  { value: 'requirement_confirmation', label: 'Requirement Confirmation' },
]

export default function ReplyGenerator() {
  const [inquiry, setInquiry] = useState('')
  const [replyType, setReplyType] = useState<ReplyType>('initial')
  const [result, setResult] = useState<ReplyResult | null>(null)
  const [matches, setMatches] = useState<ProductMatch[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState('')

  const generate = async () => {
    if (!inquiry.trim()) {
      setError('请输入客户询盘内容')
      return
    }
    setLoading(true)
    setError('')
    try {
      const matched = await api.matchProducts(inquiry.trim())
      setMatches(matched)
      setResult(await api.generateReply(inquiry.trim(), matched, replyType))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '生成回复失败')
    } finally {
      setLoading(false)
    }
  }

  const copy = async (label: string, text: string) => {
    await navigator.clipboard.writeText(text)
    setCopied(label)
    window.setTimeout(() => setCopied(''), 1600)
  }

  return (
    <section className="space-y-6">
      <div>
        <p className="text-sm font-medium text-brand-600">AI SALES REPLY</p>
        <h1 className="mt-1 text-3xl font-semibold text-slate-900">回复生成</h1>
        <p className="mt-2 text-sm text-slate-500">自动匹配产品，并生成有产品数据依据的专业外贸邮件。</p>
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <label className="text-sm font-semibold text-slate-700" htmlFor="reply-inquiry">客户询盘</label>
          <textarea
            id="reply-inquiry"
            value={inquiry}
            onChange={(event) => setInquiry(event.target.value)}
            placeholder="Paste the customer's inquiry here..."
            className="mt-2 min-h-64 w-full resize-y rounded-xl border border-slate-200 p-4 text-sm outline-none transition focus:border-brand-500 focus:ring-4 focus:ring-brand-100"
          />
          <label className="mt-5 block text-sm font-semibold text-slate-700" htmlFor="reply-type">回复类型</label>
          <select
            id="reply-type"
            value={replyType}
            onChange={(event) => setReplyType(event.target.value as ReplyType)}
            className="mt-2 w-full rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm outline-none focus:border-brand-500"
          >
            {replyTypes.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
          </select>
          {error && <p className="mt-4 rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
          <button
            type="button"
            onClick={generate}
            disabled={loading}
            className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 px-5 py-3 font-medium text-white transition hover:bg-brand-700 disabled:opacity-60"
          >
            {loading ? <Loader2 className="animate-spin" size={18} /> : <Sparkles size={18} />}
            {loading ? '正在匹配并生成...' : 'AI 生成回复'}
          </button>

          {matches.length > 0 && (
            <div className="mt-6">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">匹配产品</p>
              <div className="mt-2 space-y-2">
                {matches.map((product) => (
                  <div key={product.product_id} className="rounded-xl bg-slate-50 px-4 py-3">
                    <p className="text-sm font-medium text-slate-800">{product.product_name} · {product.model_number}</p>
                    <p className="mt-1 text-xs text-slate-500">{product.match_reason.startsWith('型号完全匹配')?'精确型号':'相关度 '+product.match_score+' 分'} · {product.match_reason}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-brand-50 text-brand-600"><Mail size={20} /></span>
            <div><h2 className="font-semibold text-slate-900">邮件草稿</h2><p className="text-xs text-slate-500">发送前请由业务员复核</p></div>
          </div>

          {!result ? (
            <div className="grid min-h-96 place-items-center text-center text-sm text-slate-400">输入询盘并生成后，邮件内容将显示在这里。</div>
          ) : (
            <div className="mt-6 space-y-5">
              <ResultBlock title="邮件标题" value={result.subject} copied={copied === 'subject'} onCopy={() => copy('subject', result.subject)} />
              <ResultBlock title="邮件正文" value={result.body} copied={copied === 'body'} onCopy={() => copy('body', result.body)} multiline />
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">跟进问题</p>
                {result.follow_up_question.length ? (
                  <ul className="mt-2 space-y-2">
                    {result.follow_up_question.map((question) => (
                      <li key={question} className="rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">{question}</li>
                    ))}
                  </ul>
                ) : <p className="mt-2 text-sm text-emerald-700">客户信息较完整，无额外确认问题。</p>}
              </div>
              {result.knowledge_sources.length > 0 && (
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">引用企业知识</p>
                  <div className="mt-2 space-y-2">
                    {result.knowledge_sources.map((source) => (
                      <div key={`${source.document_name}-${source.chunk_id}`} className="rounded-xl border border-indigo-100 bg-indigo-50 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-xs font-semibold text-indigo-800">{source.document_name} · Chunk #{source.chunk_id}</p><p className="text-[11px] text-indigo-600">{source.category} · {source.importance}</p></div>
                        <p className="mt-2 text-xs leading-5 text-indigo-700">{source.content}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

function ResultBlock({ title, value, copied, onCopy, multiline = false }: {
  title: string
  value: string
  copied: boolean
  onCopy: () => void
  multiline?: boolean
}) {
  return (
    <div>
      <div className="flex items-center justify-between">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{title}</p>
        <button type="button" onClick={onCopy} className="flex items-center gap-1 text-xs text-brand-600">
          {copied ? <Check size={14} /> : <Copy size={14} />}{copied ? '已复制' : '复制'}
        </button>
      </div>
      <div className={`mt-2 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700 ${multiline ? 'whitespace-pre-wrap leading-6' : ''}`}>{value}</div>
    </div>
  )
}
