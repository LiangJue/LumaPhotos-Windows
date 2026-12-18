import { useMemo, useState } from 'react'
import { Check, ChevronLeft, Route } from 'lucide-react'
import { Modal, Thumb } from '../common'
import { usePage } from '../cleanModel'
import type { PlaceStore, Point, Stop, Trip } from '../places'
import { MiniGrid, type Photos, type OpenPhotos } from './shared'
import './transit.css'

const reason = {
  connection: '疑似转乘 · 交通枢纽附近',
  moving: '前后位置变化快',
  brief: '短暂经过',
  manual: '手动标记',
}
function caption(s: Stop) {
  return (
    s.label + (s.nearby ? ' · ' + s.nearby + '附近' : s.districts?.length ? ' · ' + s.districts[0] : '')
  )
}

export function TransitList({
  visits,
  all,
  photos,
  gallery,
}: {
  visits: Stop[]
  all: Point[]
  photos: Photos
  gallery: OpenPhotos
}) {
  const times = useMemo(() => new Map(all.map((p) => [p.id, p.time])), [all])
  return (
    <div className="transit-list">
      <p className="geo-note">这些照片仍在相册和全库地图里。判断有误，可点「调整停留点」改回来。</p>
      {visits.map((s) => {
        const key = s.ids[0]
        const name = caption(s)
        return (
          <section key={key} className="transit-row">
            <h4 title={name}>
              <Route size={15} />
              {name}
            </h4>
            <div className="geo-note">{s.reason ? reason[s.reason] : ''}</div>
            <button
              className="geo-link"
              onClick={() => gallery('途中 · ' + name, s.ids, undefined, true)}
            >
              {times.get(key)?.slice(5, 16).replace('T', ' ') || '日期未知'} ·{' '}
              {s.ids.length.toLocaleString()} 项
            </button>
            <MiniGrid title={name} ids={s.ids} photos={photos} gallery={gallery} limit={3} chrono />
          </section>
        )
      })}
    </div>
  )
}

type Props = {
  trip: Trip
  photos: Photos
  geo: PlaceStore
  close: () => void
  saved: (key: string) => void
}

export function TransitEditor({ trip, photos, geo, close, saved }: Props) {
  const original = useMemo(() => new Set(trip.passages.flatMap((s) => s.ids)), [trip])
  const [moving, mark] = useState(original)
  const [single, select] = useState<Stop>()
  const groups = useMemo(() => {
    const rank = new Map(trip.ids.map((id, i) => [id, i]))
    return [...trip.route, ...trip.undatedStops, ...trip.passages].sort(
      (a, b) => rank.get(a.ids[0])! - rank.get(b.ids[0])!
    )
  }, [trip])
  const { first, pager } = usePage(
    single?.ids[0] || '',
    single ? single.ids.length : groups.length,
    single ? 12 : 8
  )
  const total = groups.reduce((n, s) => n + s.ids.length, 0)
  const dirty = moving.size !== original.size || [...moving].some((k) => !original.has(k))
  function set(ids: string[], transit: boolean) {
    const next = new Set(moving)
    for (const id of ids) {
      if (transit) next.add(id)
      else next.delete(id)
    }
    mark(next)
  }
  async function commit() {
    if (!dirty || geo.busy || moving.size === total) return
    const changed = await geo.apply({ op: 'classify', id: trip.id, transit: [...moving] })
    if (changed?.changed) saved(changed.changed)
  }
  return (
    <Modal
      caption="调整停留点"
      className="geo-dialog transit-editor"
      close={() => {
        if (!geo.busy) close()
      }}
    >
      <p>把经过的地方改为「途中」，或把确实到访的地方改回「停留」。点地名可以逐张调整。</p>
      <div className="transit-pager">
        {single ? (
          <button className="geo-link" onClick={() => select(undefined)}>
            <ChevronLeft size={15} />
            {caption(single)}
          </button>
        ) : (
          <strong>{trip.name}</strong>
        )}
        {pager}
      </div>
      <div className="transit-body">
        {single ? (
          <div className="geo-picker">
            {single.ids.slice(first, first + 12).map((id) => {
              const photo = photos.get(id)
              const onWay = moving.has(id)
              return photo ? (
                <button
                  key={id}
                  aria-pressed={onWay}
                  className="geo-print"
                  title={photo.name}
                  onClick={() => set([id], !onWay)}
                >
                  <Thumb a={photo} />
                  <small>{onWay ? '途中' : '停留'}</small>
                </button>
              ) : null
            })}
          </div>
        ) : (
          groups.slice(first, first + 8).map((s) => {
            const num = s.ids.filter((k) => moving.has(k)).length
            const item = photos.get(s.ids[0])
            const name = caption(s)
            return (
              <div className="transit-option" key={s.ids[0]}>
                <button className="place-result" title={name + ' · 逐张调整'} onClick={() => select(s)}>
                  <span className="geo-print">{item && <Thumb a={item} />}</span>
                  <span>
                    {name}
                    <small>
                      {item?.dated ? item.date.slice(0, 16).replace('T', ' ') + ' · ' : ''}
                      {s.ids.length.toLocaleString()} 项
                      {num > 0 && num < s.ids.length ? ' · 途中 ' + num + ' 项' : ''}
                    </small>
                  </span>
                </button>
                <div className="segdark">
                  <button
                    aria-pressed={!num}
                    className={!num ? 'chosen' : ''}
                    onClick={() => set(s.ids, false)}
                  >
                    停留
                  </button>
                  <button
                    aria-pressed={num === s.ids.length}
                    className={num === s.ids.length ? 'chosen' : ''}
                    onClick={() => set(s.ids, true)}
                  >
                    途中
                  </button>
                </div>
              </div>
            )
          })
        )}
      </div>
      <p className="fine">
        保存后会保留这段旅程的成员。途中照片不会生成停留点，也不参与自动命名。原片和已有相簿都保留。
      </p>
      <div className="geo-dialog-actions">
        <span>
          {total === moving.size
            ? '请至少留一张停留照片'
            : '停留 ' + (total - moving.size) + ' 项 · 途中 ' + moving.size + ' 项'}
        </span>
        <button className="secondary" disabled={geo.busy} onClick={close}>
          取消
        </button>
        <button
          className="primary save-transit"
          disabled={!dirty || geo.busy || moving.size === total}
          onClick={commit}
        >
          <Check size={16} />
          保存
        </button>
      </div>
    </Modal>
  )
}
