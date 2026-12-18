import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  ChevronRight,
  CopyCheck,
  Folder,
  GalleryHorizontalEnd,
  Heart,
  ImageIcon,
  Images,
  MapPinned,
  Route,
  Pin,
  PinOff,
  Plus,
  ScanLine,
  ScanSearch,
  SlidersHorizontal,
  Star,
  Trash2,
  TriangleAlert,
  Video,
  X,
  Minus,
} from 'lucide-react'
import { api, availableItems, prettyError, type Item, type Notify } from './model'
import { Icon, Live, Modal, Thumb } from './common'
import {
  captureDay,
  countTypes,
  covers,
  initialLayout,
  labels,
  matches,
  mediaTypes,
  moreTypes,
  placeTypes,
  page,
  periodLabel,
  sectionLabels,
  type Collection,
  type Layout,
  type Section,
  type View,
} from './browse'
import type { MatchState } from './cleanModel'
import { Pager } from './cleanModel'
import './placeCards.css'

export const glyph: Record<keyof typeof labels, ReactNode> = {
  all: <Images />,
  map: <MapPinned />,
  trips: <Route />,
  video: <Video />,
  live: <Live size={22} />,
  photo: <ImageIcon />,
  favorite: <Heart />,
  edited: <SlidersHorizontal />,
  review: <TriangleAlert />,
  rated: <Star />,
  screens: <ScanLine />,
  burst: <GalleryHorizontalEnd />,
  near: <ScanSearch />,
  exact: <CopyCheck />,
  trash: <Trash2 />,
}

function PlaceArt({ map }: { map: boolean }) {
  return (
    <svg aria-hidden viewBox="0 0 290 100" className="place-art">
      {map ? (
        <>
          <path fill="#286374" d="M0 0H290V100H0z" />
          <path
            fill="#539080"
            d="M0 0H224L210 19 164 28 150 58 119 67 102 100H0ZM290 0H263L249 32 203 49 174 89 146 100H290Z"
          />
          <g fill="none" stroke="#bddebc" strokeWidth="2" opacity=".58">
            <path d="M74 -5L123 103M46 52L155 23 188 -5M119 -10L150 58M227 38L252 110M196 108L225 64 301 37M274 -13L265 28 301 91" />
            <path d="M32 85L211 33 296 59" strokeWidth="4" />
          </g>
          <path fill="#d1ecff" d="M184 70Q166 51 166 41A18 18 0 1 1 202 41Q202 51 184 70" />
          <circle cx="184" cy="41" r="7" fill="#236ca5" />
        </>
      ) : (
        <>
          <circle cx="172" cy="37" r="24" fill="#ffe6a8" />
          <path fill="#c77b66" d="M0 90L83 27 112 42 146 28 207 63 265 19 290 39V100H0" />
          <path fill="#764659" d="M0 100L80 51 135 78 222 15 290 79V100Z" />
          <path fill="#ffcfbf" d="M193 36L222 15 240 32 219 25 211 33 209 28Z" />
          <path fill="#392f4e" d="M0 94L88 68 141 84 201 62 221 70 290 43V100H0" />
          <path fill="#d89781" d="M145 100Q198 88 167 84Q141 81 184 73Q152 81 182 83Q218 87 173 100" />
        </>
      )}
    </svg>
  )
}

export function useLayout(notify: Notify) {
  const [layout, set] = useState<Layout>(initialLayout)
  const [ready, enable] = useState(false)
  const queue = useRef(Promise.resolve())
  useEffect(() => {
    let alive = true
    api<Layout | null>('layout')
      .then((data) => {
        if (alive && data) {
          // 0.3 layouts had five sections. Preserve the user's order and pins.
          if (!data.sections.includes('albums'))
            data.sections.splice(data.sections.indexOf('pinned') + 1, 0, 'albums')
          if (!data.sections.includes('places'))
            data.sections.splice(data.sections.indexOf('albums') + 1, 0, 'places')
          set(data)
        }
      })
      .catch((e) => notify(prettyError(e)))
      .finally(() => {
        if (alive) enable(true)
      })
    return () => {
      alive = false
    }
  }, [])
  function save(value: Layout) {
    if (!ready) return
    set(value)
    // The WebView runs in private mode on a fresh loopback port each launch.
    queue.current = queue.current.then(async () => {
      try {
        await api('layout', value)
      } catch {
        notify('本次布局未能保存到电脑，重新打开时将使用上次的设置。')
      }
    })
  }
  return { layout, save, ready }
}

export function togglePin(layout: Layout, k: Collection): Layout {
  const has = layout.pinned.includes(k)
  return {
    ...layout,
    pinned: has ? layout.pinned.filter((x) => x !== k) : [...layout.pinned, k],
    collapsed: has ? layout.collapsed : layout.collapsed.filter((x) => x !== 'pinned'),
  }
}

function move<T>(a: T[], index: number, delta: number) {
  const copy = a.slice()
  const [key] = copy.splice(index, 1)
  copy.splice(index + delta, 0, key)
  return copy
}
function MoveButtons({
  label,
  index,
  length,
  shift,
}: {
  label: string
  index: number
  length: number
  shift: (delta: number) => void
}) {
  return (
    <>
      <Icon title={'上移' + label} disabled={!index} onClick={() => shift(-1)}>
        <ArrowUp size={16} />
      </Icon>
      <Icon title={'下移' + label} disabled={index === length - 1} onClick={() => shift(1)}>
        <ArrowDown size={16} />
      </Icon>
    </>
  )
}
export function Customize({
  layout,
  save,
  close,
  burst,
}: {
  layout: Layout
  save: (v: Layout) => void
  close: () => void
  burst: boolean
}) {
  const [draft, set] = useState(layout)
  const options = [...placeTypes, ...mediaTypes, ...moreTypes].filter(
    (k) => !draft.pinned.includes(k) && (k !== 'burst' || burst)
  )
  return (
    <Modal caption="自定精选集" close={close} className="customize">
      <div className="custom-scroll">
        <h4>固定的集合</h4>
        <div className="pref-block">
          {draft.pinned.map((k, i) => (
            <div className="custom-line" key={k}>
              <Icon title={'取消固定' + labels[k]} onClick={() => set(togglePin(draft, k))}>
                <Minus size={16} />
              </Icon>
              <span>{labels[k]}</span>
              <MoveButtons
                label={labels[k]}
                index={i}
                length={draft.pinned.length}
                shift={(d) => set({ ...draft, pinned: move(draft.pinned, i, d) })}
              />
            </div>
          ))}
        </div>
        <div className="pin-options">
          {options.map((k) => (
            <button
              key={k}
              className="mini"
              onClick={() => set(togglePin(draft, k))}
              aria-label={'固定' + labels[k]}
            >
              <Plus size={15} />
              {labels[k]}
            </button>
          ))}
        </div>
        <h4>分区顺序</h4>
        <div className="pref-block">
          {draft.sections.map((k, i) => (
            <div className="custom-line" key={k}>
              <span>{sectionLabels[k]}</span>
              <MoveButtons
                label={sectionLabels[k]}
                index={i}
                length={draft.sections.length}
                shift={(d) => set({ ...draft, sections: move(draft.sections, i, d) })}
              />
            </div>
          ))}
        </div>
        <p className="fine">设置保存在本机。取消固定只移除入口，照片和相应集合都会保留。</p>
      </div>
      <div className="custom-buttons">
        <button className="text-button" onClick={() => set(initialLayout)}>
          恢复默认
        </button>
        <span className="grow" />
        <button className="secondary" onClick={close}>
          取消
        </button>
        <button
          className="primary"
          onClick={() => {
            save(draft)
            close()
          }}
        >
          <Check size={16} />
          完成
        </button>
      </div>
    </Modal>
  )
}
export function Cover({
  image,
  title,
  sub,
  onClick,
  folder = false,
}: {
  image: Item
  title: string
  sub: string
  onClick: () => void
  folder?: boolean
}) {
  return (
    <button className="group-card" title={title} onClick={onClick}>
      <Thumb a={image} key={image.id} />
      <span className="group-text">
        <strong>
          {folder && <Folder size={16} />}
          {title}
        </strong>
        <span>{sub}</span>
      </span>
    </button>
  )
}
type Props = {
  items: Item[]
  root: string
  practice: boolean
  open: (view: View) => void
  prefs: ReturnType<typeof useLayout>
  customize: () => void
  status: MatchState
  mode: 'near' | 'all'
  bin: number | null
  expanded: Partial<Record<Section, number>>
  expand: (k: Section, index?: number) => void
  hideTip: () => void
  sectionRef: React.RefObject<HTMLElement | null>
  albumActions: ReactNode
  albumShelf: ReactNode
}
export function Collections({
  items,
  root,
  practice,
  open,
  prefs,
  customize,
  status,
  mode,
  bin,
  expanded,
  expand,
  hideTip,
  sectionRef,
  albumActions,
  albumShelf,
}: Props) {
  const { layout, save, ready } = prefs
  const { counts, days, folders } = useMemo(
    () => ({
      counts: countTypes(items),
      days: covers(items, captureDay),
      folders: covers(items, (a) => a.folder),
    }),
    [items]
  )
  const hasBurst = !!status.results?.burst?.groups.length
  const present = (k: Collection) => k !== 'burst' || hasBurst
  const pinned = layout.pinned.filter(present)
  function count(k: Collection) {
    if (k === 'map') return '按地点浏览'
    if (k === 'trips') return '按行程回看'
    if (k === 'trash') return bin === null ? '查看回收区' : bin.toLocaleString() + ' 项'
    if (k === 'near' || k === 'exact' || k === 'burst') {
      const scope = k === 'near' ? mode : k
      const data = status.results?.[scope]
      if (!status.foreign && status.scope === scope) {
        if (status.active) return '正在查找…'
        if (status.phase === 'paused') return '继续查找'
        if (status.error && !data) return '重试查找'
      }
      if (!data) return '开始查找'
      const groups = data.groups.filter((g) => !g.skip).length
      if (data.stale) return '更新查找'
      if (data.limited) return '已查 ' + data.checked?.toLocaleString() + ' 张'
      if (!groups && data.groups.length) return '已处理 ' + data.groups.length + ' 组'
      if (data.partial) return '已发现 ' + groups.toLocaleString() + ' 组'
      return groups.toLocaleString() + ' 组'
    }
    return counts[k].toLocaleString() + ' 项'
  }
  const pinCovers = useMemo(() => {
    const result: Partial<Record<Collection, Item[]>> = {}
    const byId = new Map(items.map((a) => [a.id, a]))
    for (const k of pinned) {
      if (k === 'trash' || k === 'map' || k === 'trips') continue
      if (k === 'near' || k === 'exact' || k === 'burst') {
        const first = status.results?.[k === 'near' ? mode : k]?.groups.find((s) => !s.skip)
        result[k] = first && availableItems(first.ids.slice(0, 2), byId)
      } else {
        const sample: Item[] = []
        for (const a of items) {
          if (matches(a, k)) sample.push(a)
          if (sample.length === 2) break
        }
        result[k] = sample
      }
    }
    return result
  }, [items, layout.pinned, status.results, mode])
  function enter(k: Collection) {
    open({ ...page(k), mode })
  }
  function collapse(k: Section) {
    const list = layout.collapsed
    save({ ...layout, collapsed: list.includes(k) ? list.filter((t) => t !== k) : [...list, k] })
  }
  function renderSection(k: Section) {
    const closed = layout.collapsed.includes(k)
    const entries = k === 'folders' ? folders : k === 'days' ? days : null
    if (entries && !entries.length) return null
    const all = expanded[k] !== undefined
    const limit = k === 'folders' ? 10 : 5
    const pages = Math.ceil((entries?.length || 0) / 30)
    const index = Math.max(0, Math.min(expanded[k] || 0, pages - 1))
    const first = all ? 30 * index : 0
    const pager =
      all && pages > 1 ? (
        <Pager
          index={index}
          count={pages}
          set={(next) => {
            expand(k, next)
            sectionRef.current?.querySelector('.part-' + k)?.scrollIntoView({ block: 'start' })
          }}
        />
      ) : null
    return (
      <section className={'collection-section part-' + k} data-section={k} key={k}>
        <div className="section-heading">
          <h2>
            <button aria-expanded={!closed} disabled={!ready} onClick={() => collapse(k)}>
              {sectionLabels[k]}
              <ChevronDown size={18} />
            </button>
          </h2>
          {k === 'pinned' && (
            <div className="buttons">
              {counts.review > 0 && !pinned.includes('review') && (
                <button className="review-shortcut" onClick={() => enter('review')}>
                  <TriangleAlert size={15} />
                  配对异常 · {counts.review.toLocaleString()} 项
                </button>
              )}
              <Icon title="编辑固定的集合" disabled={!ready} onClick={customize}>
                <Plus size={18} />
              </Icon>
            </div>
          )}
          {k === 'albums' && albumActions}
          {entries && !closed && entries.length > limit && (
            <div className="buttons">
              {pager}
              <button className="text-button" onClick={() => expand(k, all ? undefined : 0)}>
                {all ? '收起' : '查看全部 ' + entries.length}
              </button>
            </div>
          )}
        </div>
        {!closed &&
          (k === 'albums' ? (
            albumShelf
          ) : k === 'places' ? (
            <div className="place-cards">
              {placeTypes.map((id) => (
                <button
                  key={id}
                  className={'place-entry place-entry-' + id}
                  data-collection={id}
                  onClick={() => enter(id)}
                >
                  <PlaceArt map={id === 'map'} />
                  <span className="place-badge">{glyph[id]}</span>
                  <span>
                    <strong>{labels[id]}</strong>
                    <small>{id === 'map' ? '在离线地图上找照片' : '重温每一次出发'}</small>
                  </span>
                  <ChevronRight size={19} />
                </button>
              ))}
            </div>
          ) : entries ? (
            <div className="cover-row">
              {entries.slice(first, first + (all ? 30 : limit)).map(([v, g]) => (
                <Cover
                  key={v}
                  image={g.image}
                  folder={k === 'folders'}
                  title={k === 'folders' ? (v === '.' ? root : v) : periodLabel(v)}
                  sub={g.count.toLocaleString() + ' 项'}
                  onClick={() => open(page(k === 'folders' ? 'folder' : 'day', v))}
                />
              ))}
            </div>
          ) : k === 'pinned' ? (
            <div className={'pin-deck' + (pinned.length === 5 ? ' five' : '')}>
              {pinned.map((id) => (
                <button key={id} data-collection={id} className="jump" onClick={() => enter(id)}>
                  <span className="jump-icon">{glyph[id]}</span>
                  <span className="jump-copy">
                    <strong>{labels[id]}</strong>
                    <small>{count(id)}</small>
                  </span>
                  {pinCovers[id]?.length ? (
                    <span className="pin-stack" aria-hidden>
                      {pinCovers[id]?.map((a) => (
                        <span key={a.id}>
                          <Thumb a={a} />
                        </span>
                      ))}
                    </span>
                  ) : null}
                </button>
              ))}
              {!pinned.length && (
                <button className="jump add-pin" onClick={customize}>
                  <Plus size={18} />
                  固定常用集合
                </button>
              )}
            </div>
          ) : (
            <div className="collection-list">
              {(k === 'media' ? mediaTypes : moreTypes).filter(present).map((id) => {
                const fixed = pinned.includes(id)
                return (
                  <div className="collection-line" key={id}>
                    <button className="collection-link" data-collection={id} onClick={() => enter(id)}>
                      <span className="type-icon">{glyph[id]}</span>
                      <span>{labels[id]}</span>
                      <small>{count(id)}</small>
                      <ChevronRight size={16} />
                    </button>
                    <Icon
                      className={'pin-switch' + (fixed ? ' is-pinned' : '')}
                      disabled={!ready}
                      title={(fixed ? '取消固定' : '固定') + labels[id]}
                      aria-pressed={fixed}
                      onClick={() => save(togglePin(layout, id))}
                    >
                      {fixed ? <PinOff size={15} /> : <Pin size={15} />}
                    </Icon>
                  </div>
                )
              })}
            </div>
          ))}
        {!closed && pager && <div className="page-base">{pager}</div>}
      </section>
    )
  }
  return (
    <section ref={sectionRef} className="collections scroll-page">
      {practice && (
        <div className="practice-tip">
          <span>练习图库</span>这里是独立样张。点「截屏」练习选择和恢复，或在「相似照片」中比较构图。
          <Icon title="关闭练习提示" onClick={hideTip}>
            <X size={15} />
          </Icon>
        </div>
      )}
      {layout.sections.map(renderSection)}
    </section>
  )
}
