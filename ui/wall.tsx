import { useEffect, useRef, useState, useLayoutEffect, useMemo } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import {
  Check,
  Columns2,
  Download,
  Heart,
  Maximize2,
  ShieldCheck,
  Trash2,
  FolderPlus,
  MinusCircle,
} from 'lucide-react'
import { clamp, displayDate, itemDate, media, shot, sizeText, type Item, type Notify } from './model'
import { Icon, Thumb, useSize } from './common'
import { safety, toggleSet, type PhotoSet, type Review } from './cleanModel'

export function useSelection(items: Item[], singleOnly: boolean) {
  const [active, select] = useState(false)
  const [ids, set] = useState(new Set<string>())
  const mark = useRef('')
  const wall = useRef<HTMLDivElement | null>(null)
  const selected = useMemo(() => (ids.size ? items.filter((a) => ids.has(a.id)) : []), [items, ids])
  const movable = useMemo(() => selected.filter((a) => a.kind !== 'video' && !safety(a)), [selected])
  const batch = useMemo(
    () => (active && !singleOnly ? items.filter((a) => shot(a) !== 'maybe') : []),
    [items, active, singleOnly]
  )
  const whole = batch.length > 0 && batch.every((a) => ids.has(a.id))
  function clear() {
    mark.current = ''
    set(new Set())
  }
  function close() {
    clear()
    select(false)
  }
  function toggle(a: Item, shift = false) {
    select(true)
    const last = mark.current
    mark.current = a.id
    set((prev) => {
      if (!shift || !last || singleOnly) return toggleSet(prev, a.id)
      const i = items.findIndex((x) => x.id === last)
      const j = items.findIndex((x) => x.id === a.id)
      if (i < 0 || j < 0) return toggleSet(prev, a.id)
      const next = new Set(prev)
      for (const member of items.slice(Math.min(i, j), Math.max(i, j) + 1))
        if (shot(member) !== 'maybe' || member.id === a.id) next.add(member.id)
      return next
    })
  }
  function all() {
    if (!batch.length) return
    mark.current = ''
    set(whole ? new Set() : new Set([...ids, ...batch.map((a) => a.id)]))
  }
  function screen(notify: Notify) {
    if (!wall.current || !batch.length) return
    const frame = wall.current.getBoundingClientRect()
    const keys = new Set<string>()
    const tiles = Array.from(wall.current.querySelectorAll<HTMLElement>('.wall-cell'))
    const center = (frame.top + frame.bottom) / 2
    const middle = tiles.find((el) => {
      const rect = el.getBoundingClientRect()
      return rect.top <= center && rect.bottom >= center
    })
    tiles.forEach((el) => {
      const rect = el.getBoundingClientRect()
      if (rect.top >= frame.top - 1 && rect.bottom <= frame.bottom + 1 && el.dataset.key)
        keys.add(el.dataset.key)
    })
    if (!keys.size) {
      const next = middle ?? tiles.find((el) => el.getBoundingClientRect().top >= frame.top)
      if (next && next.getBoundingClientRect().height <= frame.height) {
        next.scrollIntoView({ block: 'center', behavior: 'instant' })
        notify('已对齐照片，请核对后再点「选择本屏」')
      } else notify('屏内没有完整显示的照片，请缩小缩略图后再试')
      return
    }
    const shown = batch.filter((a) => keys.has(a.id))
    if (!shown.length) {
      notify('本屏只有待辨认图片，请逐张勾选')
      return
    }
    const next = new Set(ids)
    const off = shown.every((a) => ids.has(a.id))
    shown.forEach((a) => (off ? next.delete(a.id) : next.add(a.id)))
    mark.current = ''
    set(next)
  }
  useEffect(() => {
    if (!ids.size || selected.length === ids.size) return
    mark.current = ''
    set(new Set(selected.map((a) => a.id)))
  }, [selected, ids])
  return {
    active,
    ids,
    selected,
    movable,
    whole,
    all,
    batch,
    screen,
    wall,
    toggle,
    clear,
    close,
    start: () => select(true),
  }
}
type Selection = ReturnType<typeof useSelection>
export function SelectionBar({
  choice,
  review,
  compare,
  favorite,
  exportOne,
  addAlbum,
  removeMember,
}: {
  choice: Selection
  review: Review
  compare: (g: PhotoSet) => void
  favorite: (value: boolean) => void
  exportOne: () => void
  addAlbum: () => void
  removeMember?: () => void
}) {
  const { selected, movable } = choice
  const count = selected.length
  const starred = count > 0 && selected.every((a) => a.favorite)
  const videos = selected.filter((a) => a.kind === 'video').length
  const protectedCount = count - videos - movable.length
  const canCompare = count >= 2 && count <= 100 && !videos
  const subtitle =
    count > 6000
      ? '每批最多操作 6,000 项，请缩小范围。'
      : !count
        ? '点按勾选，放大后可逐张核对'
        : [
            sizeText(selected.reduce((n, a) => n + a.size, 0)),
            protectedCount ? protectedCount + ' 项受保护' : '',
            !videos && count === 1 ? '再选一张可并排比较' : '',
            videos ? videos + ' 个独立视频不参与比较或移除' : '',
            !videos && count > 100 ? '比较上限 100 张' : '',
          ]
            .filter(Boolean)
            .join(' · ')
  return (
    <footer className="selection-bar clean-actions">
      <div className="selection-count" aria-live="polite">
        <strong>已选 {count.toLocaleString()} 项</strong>
        <small title={subtitle}>{subtitle}</small>
      </div>
      <span className="grow" />
      {count === 1 && (
        <Icon title="导出副本" onClick={exportOne}>
          <Download size={19} />
        </Icon>
      )}
      <button className="secondary add-album" disabled={!count || count > 6000} onClick={addAlbum}>
        <FolderPlus size={17} />
        加入相簿
      </button>
      <button
        className="secondary mark-favorite"
        disabled={!count || count > 6000}
        onClick={() => favorite(!starred)}
      >
        <Heart size={17} fill={starred ? 'currentColor' : 'none'} />
        {starred ? '取消收藏' : '收藏'}
      </button>
      <button
        className="secondary compare-selected"
        title="选择 2 到 100 张照片或实况，不含独立视频"
        disabled={!canCompare}
        onClick={() =>
          compare({
            id: 'manual',
            ids: selected.map((a) => a.id),
            pick: selected[0].id,
            kind: 'manual',
            reason: '已选',
            similarity: 0,
            metrics: {},
          })
        }
      >
        <Columns2 size={18} />
        并排比较
      </button>
      {removeMember ? (
        <button
          className="secondary remove-member"
          disabled={!count || count > 6000}
          onClick={removeMember}
        >
          <MinusCircle size={17} />
          从相簿移除
        </button>
      ) : (
        <button
          className="danger-cta"
          disabled={!movable.length || count > 6000}
          onClick={() =>
            review(
              'trash',
              movable.map((a) => a.id)
            )
          }
        >
          <Trash2 size={17} />
          {movable.length ? '核对移除 ' + movable.length + ' 项' : '核对移除'}
        </button>
      )}
    </footer>
  )
}
type Reorder = (from: string, to: string) => void
type TileProps = {
  a: Item
  choice: Selection
  open: (a: Item) => void
  shots: boolean
  move?: Reorder
  preview?: boolean
  thumbDelay: number
}
function Tile({ a, choice, open, shots, move, preview, thumbDelay }: TileProps) {
  // Rapid scrolling should not fill WebView's HTTP queue with obsolete rows.
  // Existing tiles stay mounted. New tiles still accept focus, selection and clicks.
  const [ready, allow] = useState(thumbDelay === 0)
  useEffect(() => {
    if (ready) return
    if (!thumbDelay) {
      allow(true)
      return
    }
    const timeout = window.setTimeout(() => allow(true), thumbDelay)
    return () => clearTimeout(timeout)
  }, [ready, thumbDelay])
  const [hover, set] = useState(false)
  const timer = useRef(0)
  const selected = choice.ids.has(a.id)
  const selecting = choice.active
  const off = safety(a)
  const stop = () => {
    clearTimeout(timer.current)
    set(false)
  }
  useEffect(() => () => clearTimeout(timer.current), [])
  const title =
    a.name + ' · ' + displayDate(a) + (a.dateFrom ? ' · ' + a.dateFrom : '') + ' · ' + a.folder
  return (
    <div className={'wall-cell' + (selected ? ' checked' : '')} data-key={a.id}>
      <button
        className="tile"
        draggable={!!move}
        onDragStart={(e) => {
          if (!move) return
          stop()
          e.dataTransfer.effectAllowed = 'move'
          e.dataTransfer.setData('application/x-luma-member', a.id)
        }}
        onDragOver={(e) => {
          if (!move || !e.dataTransfer.types.includes('application/x-luma-member')) return
          e.preventDefault()
          e.currentTarget.classList.add('drop-here')
        }}
        onDragLeave={(e) => e.currentTarget.classList.remove('drop-here')}
        onDrop={(e) => {
          e.preventDefault()
          e.currentTarget.classList.remove('drop-here')
          const id = e.dataTransfer.getData('application/x-luma-member')
          if (id && id !== a.id) move?.(id, a.id)
        }}
        onClick={(e) => {
          stop()
          if (!preview && (selecting || e.ctrlKey || e.shiftKey)) choice.toggle(a, e.shiftKey)
          else open(a)
        }}
        aria-label={
          (selecting ? (selected ? '取消选择 ' : '选择 ') : '') +
          (a.kind === 'live' ? '实况照片 ' : '') +
          a.name
        }
        aria-pressed={selecting ? selected : undefined}
        title={title}
        onMouseEnter={() => {
          if (
            !preview &&
            !selecting &&
            a.kind === 'live' &&
            a.seconds <= 30 &&
            !matchMedia('(prefers-reduced-motion: reduce)').matches
          )
            timer.current = window.setTimeout(() => set(true), 650)
        }}
        onMouseLeave={stop}
        onBlur={stop}
      >
        {ready && <Thumb a={a} badges={!shots} hover={hover && !selecting} />}
        {selecting && (
          <span className="tick" aria-hidden>
            {selected && <Check size={16} />}
          </span>
        )}
        {selecting && off && (
          <span className="safe-mark" title={off + '，受保护'}>
            <ShieldCheck size={15} />
            {off}
          </span>
        )}
        {shots && (
          <span className="shot-label">
            <span>
              {itemDate(a)} <small>{a.dateFrom !== '拍摄时间' && a.dateFrom}</small>
            </span>
            <small>{a.name}</small>
          </span>
        )}
      </button>
      {selecting && (
        <Icon className="peek-tile" title={'放大核对 ' + a.name} onClick={() => open(a)}>
          <Maximize2 size={15} />
        </Icon>
      )}
    </div>
  )
}

type WallProps = {
  items: Item[]
  open: (a: Item) => void
  cols: number
  shots: boolean
  choice: Selection
  onDate: (v: string, key: string, offset: number) => void
  initial: number
  saveTop: (n: number) => void
  focus: string
  offset?: number
  move?: Reorder
  preview?: boolean
}
export function Wall({
  items,
  open,
  cols,
  shots,
  choice,
  onDate,
  initial,
  saveTop,
  focus,
  offset,
  move,
  preview,
}: WallProps) {
  const { w, ref } = useSize()
  // Only remember successful thumbnail URLs in this grid. A change of cover
  // has a different URL. Keep no pixel buffers or file paths here.
  const loaded = useMemo(() => new Set<string>(), [])
  useLayoutEffect(() => {
    choice.wall.current = ref.current
    return () => {
      choice.wall.current = null
    }
  }, [choice.wall, ref])
  const horizontal = useMemo(
    () => shots && items.filter((a) => a.landscape).length > items.length * 0.6,
    [shots, items]
  )
  const gap = shots ? 14 : 2
  const n = cols
  const width = ((w || window.innerWidth) + gap) / n - gap
  const rowSize = shots ? width / (horizontal ? 1.56 : 0.74) + 48 + gap : width + gap
  const rows = useVirtualizer({
    count: Math.ceil(items.length / n),
    getScrollElement: () => ref.current,
    estimateSize: () => rowSize,
    overscan: preview ? 1 : 2,
    initialOffset: initial,
  })
  const top = rows.scrollOffset ?? 0
  const bottom = top + (rows.scrollRect?.height || window.innerHeight)
  function thumbDelay(item: Item, start: number, end: number) {
    if (loaded.has(media(item, 'thumb', item.edit?.key))) return 0
    if (end <= top || start >= bottom) return 350
    return rows.isScrolling ? 125 : 0
  }
  const jumped = useRef('')
  const firstRender = useRef(true)
  useLayoutEffect(() => {
    if (!w) return
    rows.measure()
    if (focus && focus !== jumped.current) {
      const index = items.findIndex((a) => a.id === focus)
      if (index >= 0 && firstRender.current && offset !== undefined)
        rows.scrollToOffset((Math.floor(index / n) + offset) * rowSize)
      else if (index >= 0) rows.scrollToIndex(Math.floor(index / n), { align: 'auto' })
    }
    firstRender.current = false
    jumped.current = focus
  }, [w, n, rowSize, focus])
  function updateDate(y: number) {
    const i = clamp(Math.floor(y / rowSize) * n, 0, items.length - 1)
    if (items[i]) onDate(displayDate(items[i]), items[i].id, (y / rowSize) % 1)
  }
  useLayoutEffect(() => {
    updateDate(ref.current?.scrollTop || 0)
  }, [items, n, rowSize])
  return (
    <div
      ref={ref}
      className={'wall scroll-page' + (shots ? ' shot-wall' : '') + (choice.active ? ' selecting' : '')}
      onLoadCapture={({ target }) => {
        if (!(target instanceof HTMLImageElement) || !target.naturalWidth) return
        const src = target.getAttribute('src')
        if (!src?.startsWith('media/thumb/')) return
        loaded.delete(src)
        loaded.add(src)
        if (loaded.size > 512) loaded.delete(loaded.values().next().value!)
      }}
      onScroll={(e) => {
        const y = e.currentTarget.scrollTop
        saveTop(y)
        updateDate(y)
      }}
    >
      <div style={{ position: 'relative', height: rows.getTotalSize() }}>
        {rows.getVirtualItems().map((row) => (
          <div
            className="thumb-row"
            key={row.key}
            style={{
              gridTemplateColumns: 'repeat(' + n + ',minmax(0,1fr))',
              gap,
              height: rowSize - gap,
              transform: 'translateY(' + row.start + 'px)',
            }}
          >
            {items.slice(row.index * n, (row.index + 1) * n).map((a) => (
              <Tile
                key={a.id}
                a={a}
                choice={choice}
                open={open}
                shots={shots}
                move={move}
                preview={preview}
                thumbDelay={thumbDelay(a, row.start, row.end)}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
