import {desk,type Mode} from '../workspace/service'
import { Activity, CheckCircle2, Coins, RefreshCw, Zap } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from '../api'
import type { AIModelConfig, AIUsageMetric, AIUsageSummary } from '../types'

export default function AIUsageDashboard() {
  const [mode,setMode]=useState<Mode>()
  const [usage, setUsage] = useState<AIUsageSummary | null>(null)
  const [models, setModels] = useState<AIModelConfig[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const [nextUsage, nextModels, nextMode] = await Promise.all([api.aiUsage(), api.aiModels(),desk.mode()])
      setMode(nextMode)
      setUsage(nextUsage)
      setModels(nextModels)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : '无法读取 AI 用量，请重试。')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [])
  const month = usage?.month
  const maxModelTokens = useMemo(
    () => Math.max(1, ...(usage?.by_model.map((item) => item.total_tokens) ?? [1])),
    [usage],
  )

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>

          <h1 className="page-title mt-1">AI 与用量</h1>
          <p className="page-subtitle">当前工作区的处理记录和外部请求次数。</p>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading} className="btn-secondary">
          <RefreshCw size={16} className={loading ? 'animate-spin' : ''} /> 刷新
        </button>
      </div>
      {mode&&<div className="sheet">
        <div className="sheet-head"><h2>外部模型 · {mode.model}</h2>
          <span className="chip mint">{mode.ai==='external'?'已启用':mode.ai==='mock'?'本地规则':'已阻止请求'}</span></div>
        <p>{mode.ai==='mock'?'当前使用本地规则，文本和检索均不调用外部模型。':mode.reason||'已限制每日请求数。'}</p>
        {mode.ai!=='mock'&&<p className="dim mt-2">今日外部请求 {mode.used_calls??0} 次 · 上限 {mode.daily_calls??0} 次。按 UTC 日期重置，失败也计入。实际费用请查服务商账单。</p>}
        <p className="dim">管理员可在服务端设置模型和每日请求上限。启用前请确认客户数据处理权限及服务商收费。</p>
      </div>}
      {error && <p role="alert" className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric icon={<Zap size={19} />} label="本月 Token" value={(month?.total_tokens ?? 0).toLocaleString()} />
        <Metric icon={<Coins size={19} />} label="上游计费" value={mode?.ai==='mock'?'无外部调用':'以账单为准'} />
        <Metric icon={<Activity size={19} />} label="调用次数" value={(month?.calls ?? 0).toLocaleString()} />
        <Metric icon={<CheckCircle2 size={19} />} label="成功率" value={`${(month?.success_rate ?? 0).toFixed(1)}%`} />
      </div>
      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <div className="card p-6">
          <h2 className="text-lg font-semibold text-slate-800">模型用量</h2>
          <div className="mt-5 space-y-4">
            {(usage?.by_model ?? []).map((item) => <Distribution key={item.key} item={item} max={maxModelTokens} />)}
            {!loading && !usage?.by_model.length && <p className="text-sm text-slate-400">本月暂无调用记录。</p>}
          </div>
        </div>
        <div className="card p-6">
          <h2 className="text-lg font-semibold text-slate-800">任务配置记录</h2>
          <div className="mt-4 space-y-3">
            {models.map((model) => (
              <div key={model.id} className="rounded-xl border border-slate-100 p-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="font-medium text-slate-700">{model.model_name}</span>
                  <span className="rounded-full bg-emerald-50 px-2 py-1 text-xs text-emerald-700">{model.provider}</span>
                </div>
                <p className="mt-1 text-xs text-slate-400">{model.task_type} · 最多 {model.max_tokens.toLocaleString()} · 温度 {model.temperature}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}

function Metric({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return <div className="card p-5"><span className="text-brand-600">{icon}</span><p className="mt-4 text-2xl font-semibold text-slate-800">{value}</p><p className="mt-1 text-sm text-slate-400">{label}</p></div>
}

function Distribution({ item, max }: { item: AIUsageMetric; max: number }) {
  const width = Math.max(3, item.total_tokens / max * 100)
  return <div><div className="flex justify-between text-sm"><span className="font-medium text-slate-600">{item.label}</span><span className="text-slate-400">{item.total_tokens.toLocaleString()} tokens</span></div><div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-brand-500" style={{ width: `${width}%` }} /></div></div>
}
