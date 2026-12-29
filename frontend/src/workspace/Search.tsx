import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { ArrowUpRight, Box, Inbox, Search, UsersRound, X, type LucideIcon } from 'lucide-react'
import { Link } from 'react-router-dom'
import { desk, prettyError, type Hit } from './service'

const labels: Record<Hit['kind'], string> = {
  inquiry: '询盘',
  customer: '客户',
  product: '产品',
}

const icons: Record<Hit['kind'], LucideIcon> = {
  inquiry: Inbox,
  customer: UsersRound,
  product: Box,
}

export function Finder({
  close,
  links,
}: {
  close: () => void
  links: { label: string; url: string; icon: LucideIcon }[]
}) {
  const modal = useRef<HTMLDialogElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Hit[]>([])
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)

  useEffect(() => {
    const el = modal.current!
    el.showModal()
    return () => el.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const query = q.trim()
    setHits([])
    setError('')
    setPending(!!query)
    setActiveIndex(0)
    if (!query) return
    const timer = setTimeout(
      () =>
        desk
          .search(query, controller.signal)
          .then((items) => {
            if (!controller.signal.aborted) {
              setHits(items)
              setActiveIndex(0)
            }
          })
          .catch((caught) => {
            if (!controller.signal.aborted) setError(prettyError(caught))
          })
          .finally(() => {
            if (!controller.signal.aborted) setPending(false)
          }),
      180,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [q])

  function target(hit: Hit) {
    if (hit.kind === 'inquiry') return '/inquiries/' + hit.id
    if (hit.kind === 'customer') return '/customers?customer=' + hit.id
    return '/products?id=' + hit.id
  }

  const trimmed = q.trim()
  const totalItems = trimmed ? hits.length + (pending ? 0 : 1) : links.length

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return
    if (event.key === 'ArrowDown') {
      if (totalItems > 0) {
        event.preventDefault()
        setActiveIndex((index) => (index + 1) % totalItems)
      }
      return
    }
    if (event.key === 'ArrowUp') {
      if (totalItems > 0) {
        event.preventDefault()
        setActiveIndex((index) => (index - 1 + totalItems) % totalItems)
      }
      return
    }
    if (event.key === 'Enter') {
      const anchors = listRef.current?.querySelectorAll('a')
      const chosen = anchors?.[activeIndex] || anchors?.[0]
      if (chosen) {
        event.preventDefault()
        chosen.click()
      }
    }
  }

  return (
    <dialog
      ref={modal}
      className="finder"
      onCancel={close}
      aria-label="工作台搜索"
      onClick={(event) => {
        if (event.target === modal.current) close()
      }}
    >
      <div>
        <div className="find-input">
          <Search size={18} />
          <input
            ref={inputRef}
            autoFocus
            maxLength={80}
            placeholder="搜索公司、联系人、询盘或产品型号"
            value={q}
            onChange={(event) => setQ(event.target.value)}
            onKeyDown={handleKeyDown}
          />
          {q && (
            <button
              type="button"
              className="find-clear"
              onClick={() => {
                setQ('')
                inputRef.current?.focus()
              }}
            >
              清空
            </button>
          )}
          <button type="button" className="find-close" aria-label="关闭搜索" onClick={close}>
            <X size={16} />
          </button>
        </div>

        <div ref={listRef} className="find-list">
          {trimmed ? (
            <>
              <small role="status" className="find-section-label">
                {pending
                  ? '正在查找…'
                  : error ||
                    (!hits.length
                      ? '没有找到相关记录，试试公司名称或完整型号'
                      : `匹配的业务记录 · ${hits.length}`)}
              </small>
              {hits.map((hit, index) => {
                const Icon = icons[hit.kind]
                return (
                  <Link
                    key={hit.kind + hit.id}
                    to={target(hit)}
                    onClick={close}
                    className={index === activeIndex ? 'is-active' : undefined}
                    onMouseEnter={() => setActiveIndex(index)}
                  >
                    <Icon size={17} />
                    <span>
                      <strong>{hit.title}</strong>
                      <small>{hit.detail}</small>
                    </span>
                    <em className={`find-kind find-kind-${hit.kind}`}>{labels[hit.kind]}</em>
                  </Link>
                )
              })}
              {!pending && (
                <Link
                  to={'/knowledge?q=' + encodeURIComponent(trimmed)}
                  onClick={close}
                  className={'find-knowledge' + (activeIndex === hits.length ? ' is-active' : '')}
                  onMouseEnter={() => setActiveIndex(hits.length)}
                >
                  <Search size={16} />
                  <span>在已批准的知识中搜索「{trimmed}」</span>
                  <ArrowUpRight size={15} />
                </Link>
              )}
            </>
          ) : (
            <>
              <small className="find-section-label">快捷导航</small>
              <div className="find-nav-grid">
                {links.map(({ label, url, icon: Icon }, index) => (
                  <Link
                    key={url}
                    to={url}
                    onClick={close}
                    className={index === activeIndex ? 'is-active' : undefined}
                    onMouseEnter={() => setActiveIndex(index)}
                  >
                    <Icon size={17} />
                    <span>{label}</span>
                  </Link>
                ))}
              </div>
            </>
          )}
        </div>

        <div className="find-foot" aria-hidden="true">
          <span>
            <kbd>↑</kbd>
            <kbd>↓</kbd> 选择
          </span>
          <span>
            <kbd>Enter</kbd> 打开 · <kbd>Esc</kbd> 关闭
          </span>
        </div>
      </div>
    </dialog>
  )
}
