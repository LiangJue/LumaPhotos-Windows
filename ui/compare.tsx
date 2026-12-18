import { useState, useRef, useEffect, useMemo, type PointerEvent as Ptr } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import {
  Check,
  ShieldCheck,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Trash2,
  Minus,
  Plus,
  SkipForward,
  Link2,
} from 'lucide-react'
import { Live, Icon, Thumb } from './common'
import { availableItems, media, clamp, displayDate, sizeText, type Item, type Notify } from './model'
import { kindLabel, safety, toggleSet, type PhotoSet, type Review } from './cleanModel'

type Position = { z: number; x: number; y: number }
const centered = { z: 1, x: 0, y: 0 }

function ComparePhoto({
  a,
  group,
  left,
  pos,
  setPos,
  kept,
  marked,
  choose,
  also,
  notify,
  playing,
  play,
  ready,
}: {
  a: Item
  group: PhotoSet
  left: boolean
  pos: Position
  setPos: (p: Position) => void
  kept: boolean
  marked: boolean
  choose: () => void
  also: () => void
  notify: Notify
  playing: string
  play: (v: string) => void
  ready: (k: string) => void
}) {
  const [resolution, res] = useState('')
  const [failed, fail] = useState(false)
  const [clipOn, clip] = useState(false)
  const drag = useRef<{ x: number; y: number; p: Position } | null>(null)
  const metric = group.metrics[a.id]
  const protect = safety(a)
  const isLive = a.kind === 'live'
  function down(e: Ptr<HTMLDivElement>) {
    drag.current = { x: e.clientX, y: e.clientY, p: pos }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  function move(e: Ptr<HTMLDivElement>) {
    if (!drag.current || pos.z <= 1) return
    const d = drag.current
    const bound = (pos.z - 1) / (2 * pos.z)
    setPos({
      z: pos.z,
      x: clamp(d.p.x + (e.clientX - d.x) / e.currentTarget.clientWidth / pos.z, -bound, bound),
      y: clamp(d.p.y + (e.clientY - d.y) / e.currentTarget.clientHeight / pos.z, -bound, bound),
    })
  }
  function zoom(e: React.MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    setPos(
      pos.z > 1
        ? centered
        : {
            z: 2.8,
            x: clamp(0.5 - (e.clientX - rect.left) / rect.width, -0.32, 0.32),
            y: clamp(0.5 - (e.clientY - rect.top) / rect.height, -0.32, 0.32),
          }
    )
  }
  const controls = group.reason === '清晰度与曝光' && group.pick === a.id && !protect
  return (
    <article className={'duo-photo' + (kept ? ' keeper' : '')}>
      <div className="duo-body">
        <div
          className="duo-image"
          onPointerDown={down}
          onPointerMove={move}
          onLostPointerCapture={() => (drag.current = null)}
          onDoubleClick={zoom}
          onWheel={(e) => {
            const z = clamp(pos.z - e.deltaY * 0.003, 1, 5)
            setPos(
              z === 1
                ? centered
                : {
                    ...pos,
                    z,
                    x: clamp(pos.x, -(z - 1) / (2 * z), (z - 1) / (2 * z)),
                    y: clamp(pos.y, -(z - 1) / (2 * z), (z - 1) / (2 * z)),
                  }
            )
          }}
          style={{ cursor: pos.z === 1 ? 'zoom-in' : 'grab' }}
        >
          <div
            style={{
              transform: 'scale(' + pos.z + ') translate(' + pos.x * 100 + '%,' + pos.y * 100 + '%)',
            }}
          >
            {failed ? (
              <span>原片无法打开，请检查文件</span>
            ) : (
              <img
                draggable={false}
                alt={a.name}
                src={media(a, 'photo')}
                onError={() => fail(true)}
                onLoad={(e) => {
                  res(e.currentTarget.naturalWidth + ' × ' + e.currentTarget.naturalHeight)
                  ready(a.id)
                }}
              />
            )}
            {playing === a.id && (
              <video
                src={media(a, 'movie')}
                autoPlay
                playsInline
                style={{ opacity: clipOn ? 1 : 0 }}
                onPlaying={() => clip(true)}
                onEnded={() => {
                  play('')
                  clip(false)
                }}
                onError={() => {
                  play('')
                  notify('无法播放这段实况')
                }}
              />
            )}
          </div>
        </div>
        <div className="duo-badges">
          {kept ? (
            <span className="safe-badge">
              {protect ? <ShieldCheck size={15} /> : <Check size={15} />}
              {protect || '保留'}
            </span>
          ) : controls ? (
            <span>
              <Sparkles size={14} />
              清晰度参考
            </span>
          ) : (
            <span>{left ? '左图' : '右图'}</span>
          )}
        </div>
        {isLive && (
          <button
            className="duo-motion glass"
            onClick={() => {
              clip(false)
              play(playing === a.id ? '' : a.id)
            }}
          >
            <Live size={16} />
            {playing === a.id ? (clipOn ? '停止' : '载入中') : '实况'}
          </button>
        )}
      </div>
      <div className="duo-meta">
        <div title={a.folder + ' / ' + a.name}>
          <strong>{a.name}</strong>
          {a.folder !== '.' && <small className="duo-source">{a.folder}</small>}
          <small>
            {metric ? metric.w + ' × ' + metric.h : resolution}　{sizeText(a.size)}
            {' · '}
            {a.date.slice(11, 19)}
          </small>
        </div>
        <button
          className={'mini ' + (kept ? 'green' : '')}
          disabled={!!protect || failed}
          title={protect ? '此照片受保护' : kept ? '取消保留' : '在其他照片之外也保留这一张'}
          onClick={also}
        >
          {kept ? <Check size={15} /> : <Plus size={15} />}
          {protect ? '受保护' : kept ? '已保留' : '也保留'}
        </button>
        <button className={marked ? 'duo-winner' : 'duo-choice'} disabled={failed} onClick={choose}>
          {marked ? <Check size={15} /> : <kbd>{left ? '1' : '2'}</kbd>}
          {marked ? '首选' : '选这张'}
        </button>
      </div>
    </article>
  )
}

export function Compare({
  group,
  photos,
  exit,
  skip,
  review,
  notify,
}: {
  group: PhotoSet
  photos: Map<string, Item>
  exit: () => void
  skip: () => void
  review: Review
  notify: Notify
}) {
  const items = useMemo(() => availableItems(group.ids, photos), [group, photos])
  const [anchor, pin] = useState(group.pick),
    [peer, setPeer] = useState(items.find((a) => a.id !== group.pick)?.id ?? '')
  const [winner, win] = useState(''),
    [extra, also] = useState(new Set<string>())
  const [pos, position] = useState<Position>(centered)
  const [playing, play] = useState('')
  const left = photos.get(anchor),
    right = photos.get(peer)
  const kept = useMemo(
    () => new Set(items.filter((a) => safety(a) || a.id === winner || extra.has(a.id)).map((a) => a.id)),
    [items, winner, extra]
  )
  const others = useMemo(() => items.filter((a) => !kept.has(a.id)), [items, kept])
  const [seen, see] = useState(new Set<string>())
  const ready = (k: string) => see((prev) => (prev.has(k) ? prev : new Set([...prev, k])))
  const index = items.findIndex((a) => a.id === peer)
  const strip = useRef<HTMLDivElement>(null)
  const windowed = items.length > 64
  const row = useVirtualizer({
    count: items.length,
    enabled: windowed,
    horizontal: true,
    getScrollElement: () => strip.current,
    estimateSize: () => 75,
    overscan: 4,
  })
  useEffect(() => {
    if (windowed) {
      if (index >= 0) row.scrollToIndex(index, { align: 'auto' })
      return
    }
    strip.current
      ?.querySelector('.is-right')
      ?.scrollIntoView({ behavior: 'smooth', inline: 'nearest', block: 'nearest' })
  }, [peer, windowed, index])
  function focus(key: string) {
    if (key === anchor) return
    setPeer(key)
    play('')
  }
  function next(offset: number) {
    for (let i = 1; i < items.length; i++) {
      const k = items[(index + i * offset + items.length * 2) % items.length]?.id
      if (k && k !== anchor) {
        focus(k)
        break
      }
    }
  }
  function choose(key: string) {
    if (!seen.has(key)) {
      notify('请等照片加载完成后再选留')
      return
    }
    const pos = items.findIndex((a) => a.id === peer)
    play('')
    win(key)
    also((prev) => new Set([...prev].filter((v) => v !== key)))
    pin(key)
    const toSee = items.find((a) => !seen.has(a.id) && a.id !== key && a.id !== peer && a.id !== anchor)
    if (toSee) {
      setPeer(toSee.id)
      return
    }
    for (let i = 1; i <= items.length; i++) {
      const id = items[(pos + i) % items.length]?.id
      if (id !== key && id !== anchor) {
        setPeer(id)
        return
      }
    }
    if (key !== anchor) setPeer(anchor)
  }
  function extraKeep(a: Item) {
    if (safety(a)) return
    if (winner === a.id) win('')
    else also(toggleSet(extra, a.id))
  }
  useEffect(() => {
    function keyboard(e: KeyboardEvent) {
      if (document.querySelector('.scrim')) return
      if (e.key === 'Escape') exit()
      else if (e.key === '1') choose(anchor)
      else if (e.key === '2') choose(peer)
      else if (e.key === 'ArrowLeft') next(-1)
      else if (e.key === 'ArrowRight') next(1)
      else if (e.key.toLowerCase() === 'k' && right) extraKeep(right)
      else if (e.key.toLowerCase() === 'z') position(pos.z === 1 ? { ...centered, z: 2.5 } : centered)
      else return
      e.preventDefault()
      e.stopImmediatePropagation()
    }
    window.addEventListener('keydown', keyboard, true)
    return () => window.removeEventListener('keydown', keyboard, true)
  })
  if (!left || !right || items.length < 2) return null
  const zoom = (z: number) => position({ ...centered, z: clamp(z, 1, 5) })
  const common = { group, pos, setPos: position, notify, playing, play, ready }
  const explicit = !!winner || !!extra.size
  function thumbnail(a: Item, i: number, start?: number) {
    return (
      <button
        key={a.id}
        style={start === undefined ? undefined : { position: 'absolute', left: start, top: 0 }}
        className={
          (a.id === anchor ? 'is-left' : a.id === peer ? 'is-right' : '') +
          (kept.has(a.id) ? ' is-kept' : '')
        }
        aria-label={'对比第 ' + (i + 1) + ' 张'}
        title={a.name + '　' + a.folder}
        onClick={() => focus(a.id)}
      >
        <Thumb a={a} />
        {kept.has(a.id) ? (
          <span>
            <Check size={13} />
          </span>
        ) : (
          <small>{i + 1}</small>
        )}
      </button>
    )
  }
  return (
    <div className="duo">
      <header className="duo-header">
        <Icon title={group.kind === 'manual' ? '返回选择' : '返回分组'} className="round" onClick={exit}>
          <ChevronLeft />
        </Icon>
        <div className="duo-heading">
          <strong>
            {kindLabel[group.kind]} · {items.length} 张
          </strong>
          <small>{displayDate(items[0])}</small>
        </div>
        <div className="zoom-links">
          <Icon title="缩小" onClick={() => zoom(pos.z - 0.5)} disabled={pos.z <= 1}>
            <Minus size={16} />
          </Icon>
          <button onClick={() => position(centered)} title="还原缩放">
            <Link2 size={15} />
            同步 {Math.round(pos.z * 100)}%
          </button>
          <Icon title="放大" onClick={() => zoom(pos.z + 0.5)} disabled={pos.z >= 5}>
            <Plus size={16} />
          </Icon>
        </div>
        <div className="grow" />
        <span className="seen-status">
          已查看 {seen.size} / {items.length}
        </span>
        {group.kind !== 'manual' && (
          <button className="mini" onClick={skip}>
            <SkipForward size={16} />
            {group.retained ? '重新挑选' : group.skip ? '撤回跳过' : '跳过这组'}
          </button>
        )}
      </header>
      <div className="duo-content">
        <ComparePhoto
          key={'a' + anchor}
          {...common}
          a={left}
          left={true}
          marked={winner === anchor}
          kept={kept.has(anchor)}
          choose={() => choose(anchor)}
          also={() => extraKeep(left)}
        />
        <ComparePhoto
          key={'b' + peer}
          {...common}
          a={right}
          left={false}
          marked={winner === peer}
          kept={kept.has(peer)}
          choose={() => choose(peer)}
          also={() => extraKeep(right)}
        />
      </div>
      <div className="duo-stripbar">
        <Icon title="上一张对比图  ←" disabled={items.length === 2} onClick={() => next(-1)}>
          <ChevronLeft />
        </Icon>
        <div className="duo-strip" ref={strip}>
          {windowed ? (
            <div style={{ position: 'relative', width: row.getTotalSize(), height: 55, flexShrink: 0 }}>
              {row.getVirtualItems().map((v) => thumbnail(items[v.index], v.index, v.start))}
            </div>
          ) : (
            items.map((a, i) => thumbnail(a, i))
          )}
        </div>
        <Icon title="下一张对比图  →" disabled={items.length === 2} onClick={() => next(1)}>
          <ChevronRight />
        </Icon>
      </div>
      <div className="duo-legend">
        {items.some((a) => a.kind === 'live') && group.kind !== 'exact'
          ? '按静态原片比较，实况里的动作可能不同，请先点「实况」检查。'
          : '双击放大，拖动同步查看细节。用 1 / 2 选首选，方向键切换右图。'}
      </div>
      <footer className="clean-actions">
        <div>
          <strong>
            {explicit
              ? '保留 ' + kept.size + ' 张 · 待移除 ' + others.length + ' 张'
              : '选出最想留的一张'}
          </strong>
          <small>
            {explicit && others.length > 6000
              ? '每次最多核对 6,000 项，请按日期或相簿缩小范围。'
              : explicit
                ? others.some((a) => !seen.has(a.id))
                  ? '待移除里有 ' +
                    others.filter((a) => !seen.has(a.id)).length +
                    ' 张尚未放大查看，请在下一步核对。'
                  : '下一步核对其余照片，尚未移动文件。'
                : '选中的首选会固定在左侧。「也保留」可多留几张。'}
          </small>
        </div>
        {explicit && (
          <button
            className="text-button"
            onClick={() => {
              also(new Set())
              win('')
            }}
          >
            重选
          </button>
        )}
        <div className="grow" />
        <button
          className="danger-cta"
          disabled={!explicit || !others.length || others.length > 6000}
          onClick={() => {
            play('')
            review(
              'trash',
              others.map((a) => a.id),
              [...kept]
            )
          }}
        >
          <Trash2 size={17} />
          {!explicit ? '先选保留项' : !others.length ? '全部保留' : '核对其余 ' + others.length + ' 张'}
        </button>
      </footer>
    </div>
  )
}
