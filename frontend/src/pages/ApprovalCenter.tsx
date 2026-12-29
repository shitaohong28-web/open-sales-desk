import {
  AlertCircle,
  Bot,
  CheckCircle2,
  Clock3,
  FileSearch,
  Loader2,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import type { PendingReply, ReplyReviewResult } from '../types'

const replyStatusStyle: Record<string, string> = {
  DRAFT: 'bg-slate-100 text-slate-600',
  REVIEWING: 'bg-sky-50 text-sky-700',
  APPROVED: 'bg-emerald-50 text-emerald-700',
  SENT: 'bg-indigo-50 text-indigo-700',
  FAILED: 'bg-rose-50 text-rose-700',
}

const riskStyle: Record<string, string> = {
  LOW: 'border-emerald-100 bg-emerald-50 text-emerald-700',
  MEDIUM: 'border-amber-100 bg-amber-50 text-amber-700',
  HIGH: 'border-rose-100 bg-rose-50 text-rose-700',
}

const riskLabel: Record<string, string> = {
  LOW: '低风险',
  MEDIUM: '中风险',
  HIGH: '高风险',
}

type ReviewStatus = 'DRAFT' | 'REVIEWING' | 'APPROVED'

export default function ApprovalCenter() {
  const [replies, setReplies] = useState<PendingReply[]>([])
  const [notes, setNotes] = useState<Record<number, string>>({})
  const [loading, setLoading] = useState(true)
  const [reviewingId, setReviewingId] = useState<number | null>(null)
  const [lastReview, setLastReview] = useState<ReplyReviewResult | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      setReplies(await api.pendingReplies())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '待审批回复加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const review = async (reply: PendingReply, status: ReviewStatus) => {
    setReviewingId(reply.id)
    setError('')
    setMessage('')
    try {
      const result = await api.reviewReply(reply.id, {
        status,
        review_note: notes[reply.id]?.trim() || undefined,
      })
      setLastReview(result)
      setMessage(
        status === 'APPROVED'
          ? `回复 #${reply.id} 已批准。系统不会自动发送邮件。`
          : status === 'REVIEWING'
            ? `回复 #${reply.id} 已提交审核。`
            : `回复 #${reply.id} 已退回草稿。`,
      )
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '回复审批失败')
    } finally {
      setReviewingId(null)
    }
  }

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>

          <h1 className="page-title mt-1">AI 回复审批中心</h1>
          <p className="page-subtitle">
            审核 AI 草稿、安全风险和知识引用。批准仅更新审批状态，不会发送邮件。
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-600 transition hover:border-brand-300 hover:text-brand-700 disabled:opacity-60"
        >
          <RefreshCw className={loading ? 'animate-spin' : ''} size={16} />
          刷新
        </button>
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <SummaryCard
          icon={<FileSearch size={20} />}
          label="待处理草稿"
          value={replies.filter((reply) => reply.status === 'DRAFT').length}
          color="bg-slate-100 text-slate-600"
        />
        <SummaryCard
          icon={<Clock3 size={20} />}
          label="审核中"
          value={replies.filter((reply) => reply.status === 'REVIEWING').length}
          color="bg-sky-50 text-sky-700"
        />
        <SummaryCard
          icon={<ShieldAlert size={20} />}
          label="中高风险"
          value={replies.filter((reply) => reply.risk_level !== 'LOW').length}
          color="bg-amber-50 text-amber-700"
        />
      </div>

      {error && (
        <p className="flex items-center gap-2 rounded-xl border border-rose-100 bg-rose-50 p-4 text-sm text-rose-700">
          <AlertCircle size={17} />
          {error}
        </p>
      )}
      {message && (
        <p className="flex items-center gap-2 rounded-xl border border-emerald-100 bg-emerald-50 p-4 text-sm text-emerald-700">
          <CheckCircle2 size={17} />
          {message}
          {lastReview && (
            <span className="ml-auto text-xs">
              当前状态：{lastReview.status}
            </span>
          )}
        </p>
      )}

      {loading ? (
        <div className="card grid min-h-72 place-items-center text-slate-400">
          <Loader2 className="animate-spin" />
        </div>
      ) : replies.length === 0 ? (
        <div className="card grid min-h-72 place-items-center px-6 text-center">
          <div>
            <CheckCircle2 className="mx-auto text-emerald-200" size={52} />
            <p className="mt-4 font-medium text-slate-600">暂无待审批回复</p>
            <p className="mt-1 text-sm text-slate-400">
              新生成的 AI 回复草稿会自动进入这里。
            </p>
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          {replies.map((reply) => {
            const busy = reviewingId === reply.id
            const riskLevel = reply.risk_level || 'LOW'

            return (
              <article key={reply.id} className="card overflow-hidden">
                <header className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 px-5 py-4 md:px-6">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand-50 text-brand-600">
                        <Bot size={18} />
                      </span>
                      <div className="min-w-0">
                        <h2 className="truncate font-semibold text-slate-800">
                          {reply.subject || '（无主题）'}
                        </h2>
                        <p className="mt-1 text-xs text-slate-400">
                          V{reply.version} · {reply.reply_type} · {reply.created_by}
                          {' · '}
                          {formatTime(reply.created_at)}
                        </p>
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${
                      riskStyle[riskLevel] ?? riskStyle.LOW
                    }`}>
                      {riskLabel[riskLevel] ?? riskLevel}
                    </span>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                      replyStatusStyle[reply.status] ?? 'bg-slate-100 text-slate-600'
                    }`}>
                      {reply.status}
                    </span>
                    <Link
                      to={`/inquiries/${reply.inquiry_id}`}
                      className="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-medium text-brand-700 hover:underline"
                    >
                      询盘 #{reply.inquiry_id}
                    </Link>
                  </div>
                </header>

                <div className="grid gap-6 p-5 md:p-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(300px,0.6fr)]">
                  <div className="min-w-0">
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                      邮件正文
                    </p>
                    <div className="max-h-[430px] overflow-y-auto rounded-xl border border-slate-100 bg-slate-50 p-4">
                      <p className="whitespace-pre-wrap break-words text-sm leading-6 text-slate-700">
                        {reply.body}
                      </p>
                    </div>

                    <label className="mt-4 block text-sm font-medium text-slate-600">
                      审批意见
                      <textarea
                        value={notes[reply.id] ?? ''}
                        onChange={(event) => {
                          setNotes((current) => ({
                            ...current,
                            [reply.id]: event.target.value,
                          }))
                        }}
                        rows={3}
                        placeholder="可选：记录修改建议或批准说明"
                        className="mt-2 w-full resize-y rounded-xl border border-slate-200 px-4 py-3 text-sm leading-6 outline-none transition focus:border-brand-500"
                      />
                    </label>
                  </div>

                  <aside className="space-y-4">
                    <section className={`rounded-xl border p-4 ${
                      riskStyle[riskLevel] ?? riskStyle.LOW
                    }`}>
                      <div className="flex items-center gap-2">
                        <ShieldAlert size={17} />
                        <h3 className="text-sm font-semibold">回复安全检查</h3>
                      </div>
                      {reply.warnings.length === 0 ? (
                        <p className="mt-3 text-xs leading-5">
                          未发现价格、库存、认证或交期相关风险。
                        </p>
                      ) : (
                        <ul className="mt-3 list-disc space-y-2 pl-5 text-xs leading-5">
                          {reply.warnings.map((warning, index) => (
                            <li key={`${reply.id}-warning-${index}`}>{warning}</li>
                          ))}
                        </ul>
                      )}
                    </section>

                    <section className="rounded-xl border border-indigo-100 bg-indigo-50/60 p-4">
                      <h3 className="text-sm font-semibold text-indigo-800">知识引用依据</h3>
                      {reply.knowledge_sources.length === 0 ? (
                        <p className="mt-3 text-xs leading-5 text-indigo-600">
                          此草稿没有关联知识来源，请重点核实事实性内容。
                        </p>
                      ) : (
                        <div className="mt-3 max-h-64 space-y-3 overflow-y-auto">
                          {reply.knowledge_sources.map((source) => (
                            <div
                              key={`${source.document_name}-${source.chunk_id}`}
                              className="rounded-lg border border-indigo-100 bg-white/80 p-3"
                            >
                              <p className="text-xs font-semibold text-indigo-800">
                                {source.document_name} · Chunk #{source.chunk_id}
                              </p>
                              <p className="mt-1 text-[11px] font-medium text-indigo-500">
                                {source.category} · {source.importance}
                              </p>
                              <p className="mt-2 line-clamp-4 text-xs leading-5 text-indigo-700">
                                {source.content}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </section>
                  </aside>
                </div>

                <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50 px-5 py-4 md:px-6">
                  <p className="text-xs text-slate-400">
                    <Send className="mr-1 inline" size={13} />
                    所有审批动作均不触发邮件发送。
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void review(reply, 'DRAFT')}
                      disabled={busy || reply.status === 'DRAFT'}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs font-medium text-slate-600 transition hover:border-slate-300 disabled:opacity-50"
                    >
                      {busy ? <Loader2 className="animate-spin" size={14} /> : <RotateCcw size={14} />}
                      退回草稿
                    </button>
                    <button
                      type="button"
                      onClick={() => void review(reply, 'REVIEWING')}
                      disabled={busy || reply.status === 'REVIEWING'}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-sky-200 bg-sky-50 px-3.5 py-2.5 text-xs font-medium text-sky-700 transition hover:bg-sky-100 disabled:opacity-50"
                    >
                      {busy ? <Loader2 className="animate-spin" size={14} /> : <Clock3 size={14} />}
                      提交审核
                    </button>
                    <button
                      type="button"
                      onClick={() => void review(reply, 'APPROVED')}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50"
                    >
                      {busy
                        ? <Loader2 className="animate-spin" size={14} />
                        : <CheckCircle2 size={14} />}
                      批准草稿
                    </button>
                  </div>
                </footer>
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}

function SummaryCard({
  icon,
  label,
  value,
  color,
}: {
  icon: React.ReactNode
  label: string
  value: number
  color: string
}) {
  return (
    <div className="card flex items-center gap-4 p-5">
      <span className={`grid h-11 w-11 place-items-center rounded-xl ${color}`}>{icon}</span>
      <div>
        <p className="text-2xl font-bold text-slate-800">{value}</p>
        <p className="mt-1 text-xs text-slate-400">{label}</p>
      </div>
    </div>
  )
}

function formatTime(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}
