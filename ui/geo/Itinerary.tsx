import { ChevronLeft, ChevronRight, CornerUpLeft, Focus, MapPin } from 'lucide-react'
import { Icon } from '../common'
import { usePage } from '../cleanModel'
import { fmtDate } from '../model'
import type { Point, Stop, Trip } from '../places'
import { MiniGrid, type OpenPhotos, type Photos } from './shared'

// An undated manual addition has a map position, but no position in the sequence.
export function cityVisits(trip: Trip) {
  if (!trip.undatedStops.length) return trip.stops
  const unknown = new Set(trip.undatedStops.flatMap((s) => s.ids))
  const areas = new Map(trip.route.map((s) => [s.ids[0], s.districts || []]))
  return trip.stops
    .map((s) => {
      const ids = s.ids.filter((k) => !unknown.has(k))
      const districts = [...new Set(ids.flatMap((k) => areas.get(k) || []))]
      return { ...s, ids, districts }
    })
    .filter((s) => s.ids.length)
}

type Props = {
  route: Stop[]
  unknown: Stop[]
  first: number
  size: number
  current: number
  compact: boolean
  points: Map<string, Point>
  photos: Photos
  gallery: OpenPhotos
  focus: (i: number) => void
  locateUnknown: (s: Stop) => void
}

function times(start: string, end: string) {
  if (!start) return '时间未知'
  const at = start.slice(11, 16)
  if (!end || start.slice(0, 16) === end.slice(0, 16)) return at
  const sameDay = start.slice(0, 10) === end.slice(0, 10)
  return (
    at +
    ' – ' +
    (sameDay ? '' : fmtDate(end, start.slice(0, 4) === end.slice(0, 4)) + ' ') +
    end.slice(11, 16)
  )
}

function location(s: Stop, compact: boolean) {
  const districts = s.districts || []
  if (compact) return { name: s.label, rest: districts }
  const first = s.nearby || districts[0]
  if (!first) return { name: s.label, rest: [] }
  return {
    name: s.label + ' · ' + first + (s.nearby ? '附近' : ''),
    rest: districts.filter((d) => d !== first && !first.startsWith(d + ' · ')),
  }
}

function MoreAreas({ values }: { values: string[] }) {
  if (!values.length) return null
  return (
    <div className="stop-areas">
      {values.slice(0, 2).map((d) => (
        <span key={d}>{d}</span>
      ))}
      {values.length > 2 && (
        <details>
          <summary>还有 {values.length - 2} 个区域</summary>
          {values.slice(2).map((d) => (
            <span key={d}>{d}</span>
          ))}
        </details>
      )}
    </div>
  )
}

type ToolbarProps = Pick<Props, 'route' | 'current' | 'compact' | 'focus'> & {
  mode: (compact: boolean) => void
}
export function RouteToolbar({ route, current, compact, focus, mode }: ToolbarProps) {
  return (
    <div className="route-toolbar">
      <div className="route-mode" role="group" aria-label="路线详略">
        <button aria-pressed={!compact} onClick={() => mode(false)}>
          详细路线
        </button>
        <button aria-pressed={compact} onClick={() => mode(true)}>
          按城市
        </button>
      </div>
      <div className="route-step" role="group" aria-label="逐站回看">
        <Icon title="上一站" disabled={current <= 0} onClick={() => focus(current - 1)}>
          <ChevronLeft size={16} />
        </Icon>
        <button className="route-all" title="查看全程" aria-live="polite" onClick={() => focus(-1)}>
          {current < 0 ? '全程' : current + 1 + ' / ' + route.length}
        </button>
        <Icon
          title={current < 0 ? '从第一站开始' : '下一站'}
          disabled={current === route.length - 1}
          onClick={() => focus(current + 1)}
        >
          <ChevronRight size={16} />
        </Icon>
      </div>
    </div>
  )
}

export function Itinerary({
  route,
  unknown,
  first,
  size,
  current,
  compact,
  points,
  photos,
  gallery,
  focus,
  locateUnknown,
}: Props) {
  const stamp = (id: string) => points.get(id)?.time || ''
  const at = (i: number) => stamp(route[i].ids[0])
  const undated = usePage(unknown[0]?.ids[0] || '', unknown.length, 8)
  return (
    <>
      {!route.length ? (
        <p className="geo-note">
          {unknown.length
            ? '这些拍摄点没有可靠时间，已单独列出。'
            : '暂无已定位的照片。手动加入的照片仍可查看。'}
        </p>
      ) : (
        <div className="route-itinerary">
          <p className="geo-note route-hint">
            {compact ? '同城连续拍摄合看，重访会另列。' : '按拍摄时间排列，地名按附近区域估算。'}
          </p>
          {route.slice(first, first + size).map((s, offset) => {
            const i = first + offset
            const start = at(i)
            const end = stamp(s.ids[s.ids.length - 1])
            const { name, rest } = location(s, compact)
            const levels = name.split(' · ')
            const street = levels.length > 2 ? levels.pop() : undefined
            const date = start.slice(0, 10)
            const showDay = date && (!offset || date !== at(i - 1).slice(0, 10))
            const period = times(start, end)
            return (
              <section key={s.ids[0]} className={'route-visit' + (showDay ? ' new-date' : '')}>
                {showDay && (
                  <div className="route-date">
                    <time dateTime={date}>
                      {fmtDate(date, i > 0 && at(i - 1).slice(0, 4) === date.slice(0, 4) && !!offset)}
                    </time>
                  </div>
                )}
                <div className={'geo-stop' + (i === current ? ' active' : '')} data-stop={i + 1}>
                  <button
                    className="geo-stop-head"
                    aria-current={i === current ? 'step' : undefined}
                    aria-label={'定位到第' + (i + 1) + '站 ' + name}
                    title={'在地图上查看 ' + name}
                    onClick={() => focus(i)}
                  >
                    <span>{i + 1}</span>
                    <strong>
                      {levels.join(' · ')}
                      {street && <small>{street}</small>}
                    </strong>
                    <Focus size={15} />
                  </button>
                  <div className="geo-stop-desc">
                    <MoreAreas values={rest} />
                    {s.returnTo && (
                      <button
                        className="geo-link revisit"
                        title={'回看第 ' + s.returnTo + ' 站'}
                        onClick={() => focus(s.returnTo! - 1)}
                      >
                        <CornerUpLeft size={13} />
                        回到第 {s.returnTo} 站附近
                      </button>
                    )}
                    <button
                      className="geo-link stop-photos"
                      title={'查看这一站的 ' + s.ids.length.toLocaleString() + ' 项'}
                      onClick={() => gallery(name, s.ids, undefined, true)}
                    >
                      <span>
                        {!showDay && date ? date.slice(5) + ' ' : ''}
                        {period}
                      </span>
                      <span>
                        {s.ids.length.toLocaleString()} 项 <ChevronRight size={13} />
                      </span>
                    </button>
                    <MiniGrid
                      title={name}
                      ids={s.ids}
                      photos={photos}
                      gallery={gallery}
                      limit={3}
                      chrono
                      spread
                    />
                  </div>
                </div>
              </section>
            )
          })}
        </div>
      )}
      {first + size >= route.length && unknown.length > 0 && (
        <section className="route-unknown">
          <h4>拍摄时间未知 · {unknown.reduce((n, s) => n + s.ids.length, 0).toLocaleString()} 项</h4>
          {unknown.slice(undated.first, undated.first + 8).map((s) => {
            const { name } = location(s, false)
            return (
              <div key={s.ids[0]}>
                <button className="geo-link" onClick={() => locateUnknown(s)}>
                  <MapPin size={15} />
                  {name}
                </button>
                <MiniGrid title={name} ids={s.ids} photos={photos} gallery={gallery} limit={3} />
              </div>
            )
          })}
          {undated.pager}
        </section>
      )}
    </>
  )
}
