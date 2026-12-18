import React, { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import {
  CircleDashed,
  CircleDot,
  Heart,
  TriangleAlert,
  Play,
  FileImage,
  X,
  Check,
  LoaderCircle,
} from 'lucide-react'
import {
  api,
  type Info,
  type Item,
  type Recipe,
  media,
  stamp,
  needColor,
  tone,
  issueName,
  warn,
} from './model'

export const Icon = ({
  children,
  title,
  className = '',
  ...props
}: { children: ReactNode; title: string } & React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <button type="button" aria-label={title} title={title} className={'icon-btn ' + className} {...props}>
    {children}
  </button>
)
export const Spinner = ({ label = '' }: { label?: string }) => (
  <span className="spinbox" role="status">
    <LoaderCircle className="rotate" size={21} />
    {label}
  </span>
)
export function Live({ size = 19 }: { size?: number }) {
  return (
    <span className="live-glyph" style={{ width: size, height: size }} aria-hidden>
      <CircleDashed size={size} strokeWidth={1.8} />
      <CircleDot size={size * 0.69} strokeWidth={2.2} />
    </span>
  )
}
export function Modal({
  close,
  children,
  caption = '',
  className = '',
}: {
  close: () => void
  children: ReactNode
  caption?: string
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const latestClose = useRef(close)
  latestClose.current = close
  useEffect(() => {
    const active = document.activeElement as HTMLElement
    box.current?.focus({ preventScroll: true })
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.stopPropagation()
        e.preventDefault()
        latestClose.current()
      }
      if (e.key === 'Tab') {
        const focusable = box.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea,[tabindex="0"]'
        )
        if (!focusable?.length) return
        const last = focusable[focusable.length - 1],
          first = focusable[0]
        if (e.shiftKey && (document.activeElement === first || document.activeElement === box.current)) {
          e.preventDefault()
          last.focus()
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault()
          first.focus()
        }
      }
    }
    const here = box.current
    here?.addEventListener('keydown', onKey)
    return () => {
      here?.removeEventListener('keydown', onKey)
      active?.focus?.({ preventScroll: true })
    }
  }, [])
  return (
    <div
      className="scrim"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <div
        className={'panel ' + className}
        role="dialog"
        aria-modal="true"
        aria-label={caption}
        ref={box}
        tabIndex={-1}
      >
        {caption && (
          <div className="modal-title">
            <h2>{caption}</h2>
            <Icon title="关闭" onClick={close}>
              <X size={18} />
            </Icon>
          </div>
        )}
        {children}
      </div>
    </div>
  )
}
export function Row({
  icon,
  checked,
  label,
  sub,
  action,
  onClick,
  disabled = false,
}: {
  icon?: ReactNode
  checked?: boolean
  label: string
  action?: string
  sub?: string
  onClick: () => void
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      className="pref-row"
      data-action={action}
      disabled={disabled}
      onClick={onClick}
    >
      {icon}
      <span className="col">
        {label}
        {sub && <small>{sub}</small>}
      </span>
      {checked && <Check size={18} className="blue" />}
    </button>
  )
}
export function useSize() {
  const ref = useRef<HTMLDivElement>(null)
  const [dim, set] = useState({ w: 0, h: 0 })
  useEffect(() => {
    const observer = new ResizeObserver(([e]) =>
      set({ w: e.contentRect.width, h: e.contentRect.height })
    )
    if (ref.current) observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return { ref, ...dim }
}
export function colorStyle(r?: Recipe | null) {
  if (!r) return ''
  const { curves, v } = tone(r)
  const b = Number(curves[1].split(' ')[16]) * 2
  return 'brightness(' + b + ') contrast(' + (1 + r.contrast / 180) + ') saturate(' + v + ')'
}
export function Tone({ value, id }: { value: Recipe; id: string }) {
  if (!needColor(value)) return null
  const { curves, v } = tone(value)
  return (
    <svg width="0" height="0" aria-hidden className="defs">
      <defs>
        <filter id={id} colorInterpolationFilters="sRGB">
          <feComponentTransfer>
            <feFuncR type="table" tableValues={curves[0]} />
            <feFuncG type="table" tableValues={curves[1]} />
            <feFuncB type="table" tableValues={curves[2]} />
          </feComponentTransfer>
          <feColorMatrix type="saturate" values={String(v)} />
        </filter>
      </defs>
    </svg>
  )
}
function HoverClip({ a, filter, transform }: { a: Item; filter?: string; transform: string }) {
  const v = useRef<HTMLVideoElement>(null)
  const [inFrame, setInFrame] = useState(false)
  const [ready, got] = useState(false)
  useEffect(() => {
    let stopped = false
    const video = v.current!
    const start = async () => {
      let begin = 0,
        finish = a.seconds
      if (a.edit && (a.edit.start || a.edit.end != null)) {
        const d = await api<Info>('detail/' + a.id)
        begin = d.frames[a.edit.start] || 0
        finish = d.frames[(a.edit.end ?? d.frames.length - 1) + 1] ?? a.seconds
      }
      if (stopped) return
      video.muted = true
      video.currentTime = begin + 0.0001
      video.ontimeupdate = () => {
        if (video.currentTime >= finish - 0.01) {
          video.pause()
          setInFrame(false)
        }
      }
      await video.play()
      if (!stopped) setInFrame(true)
    }
    if (ready) start().catch(() => setInFrame(false))
    return () => {
      stopped = true
      video.ontimeupdate = null
      video.pause()
    }
  }, [ready])
  return (
    <video
      ref={v}
      tabIndex={-1}
      aria-hidden
      muted
      playsInline
      className="object"
      preload="auto"
      src={media(a, 'movie')}
      style={{ transform, filter, opacity: inFrame ? 1 : 0 }}
      onLoadedData={() => got(true)}
      onEnded={() => setInFrame(false)}
    />
  )
}
export function Thumb({
  a,
  badges = false,
  priority = false,
  hover = false,
}: {
  a: Item
  badges?: boolean
  priority?: boolean
  hover?: boolean
}) {
  const [fail, set] = useState(false)
  const r = a.edit
  const id = 't' + useId().replace(/\W/g, '')
  const [x, y, w, h] = r?.crop ?? [0, 0, 1, 1]
  const rotate = 'scaleX(' + (r?.flip ? -1 : 1) + ') rotate(' + (r?.turn ?? 0) * 90 + 'deg)'
  return (
    <>
      {fail ? (
        <div className="failed">
          <FileImage size={26} />
          {badges && <small>{a.name}</small>}
        </div>
      ) : (
        <div
          className="thumb-content"
          style={{
            transform:
              'translate(' +
              ((0.5 - x - w / 2) * 100) / w +
              '%,' +
              ((0.5 - y - h / 2) * 100) / h +
              '%) scale(' +
              1 / Math.max(w, h) +
              ')',
          }}
        >
          {r && <Tone value={r} id={id} />}
          <img
            alt=""
            className="object"
            src={media(a, 'thumb', r?.key)}
            loading={priority ? 'eager' : 'lazy'}
            draggable={false}
            style={{ transform: rotate, filter: r && needColor(r) ? 'url(#' + id + ')' : undefined }}
            onError={() => set(true)}
          />
          {hover && (
            <HoverClip
              a={a}
              transform={rotate}
              filter={r && needColor(r) ? 'url(#' + id + ')' : undefined}
            />
          )}
        </div>
      )}
      {badges && (
        <>
          {a.kind === 'live' && (
            <span className="badge tl">
              <Live size={18} />
            </span>
          )}
          {warn(a) && (
            <span title={issueName[a.status]} className="badge tr">
              <TriangleAlert size={17} color="#ffcf41" />
            </span>
          )}
          {a.favorite && (
            <span className="badge bl">
              <Heart fill="currentColor" size={17} />
            </span>
          )}
          {a.kind === 'video' && (
            <span className="badge br">
              <Play size={12} fill="white" />
              {stamp(a.seconds)}
            </span>
          )}
        </>
      )}
    </>
  )
}
