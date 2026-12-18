import { useMemo, useState } from 'react'
import { CalendarDays, ChevronRight, MapPinned, Route, Search, X, House } from 'lucide-react'
import { Icon, Thumb } from '../common'
import { Pager } from '../cleanModel'
import { captureDay } from '../browse'
import type { Lens, LocationData, PlaceStore, Trip } from '../places'
import { shot } from '../model'
import { GettingStarted } from './indexControl'
import { period, type Photos, Scroll } from './shared'

type Props = {
  data: LocationData
  geo: PlaceStore
  year: string
  lens: Lens
  photos: Photos
  openTrip: (key: string) => void
  manage: () => void
  map: () => void
  settings: () => void
  album: (t: Trip) => void
}
const limit = 24
function cover(trip: Trip, photos: Photos) {
  // Rank existing metadata only. No decoding or background content analysis.
  const moving = new Set(trip.passages.flatMap((s) => s.ids))
  let winner = photos.get(trip.ids[0]),
    top = -Infinity
  trip.ids.forEach((id, i) => {
    const a = photos.get(id)
    if (!a || moving.has(id)) return
    const score =
      (a.favorite ? 100 : 0) +
      (a.stars || 0) * 12 +
      (a.edit ? 6 : 0) +
      (a.landscape ? 4 : 0) +
      (a.kind === 'live' ? 3 : a.kind === 'video' ? -2 : 0) -
      (shot(a) ? 15 : 0) -
      Math.abs(i / trip.ids.length - 0.38)
    if (score > top) {
      winner = a
      top = score
    }
  })
  return winner
}

export function Trips({ data, geo, year, lens, photos, openTrip, manage, album, map, settings }: Props) {
  const [query, find] = useState(lens.query || '')
  const [page, go] = useState(lens.page || 0)
  const [snapshot, reset] = useState(0)
  const list = useMemo(() => {
    const q = query.trim().toLowerCase()
    return data.trips.filter((t) => {
      if (year === 'unknown' && t.start) return false
      if (
        year &&
        year !== 'unknown' &&
        !t.ids.some((k) => {
          const a = photos.get(k)
          return !!a && captureDay(a).startsWith(year)
        })
      )
        return false
      if (!q) return true
      return [
        t.name,
        t.start,
        t.end,
        period(t),
        ...t.stops.flatMap((s) => [s.label, ...(s.districts || [])]),
        ...t.route.map((s) => s.nearby || ''),
      ]
        .join(' ')
        .toLowerCase()
        .includes(q)
    })
  }, [data.trips, year, photos, query])
  const pages = Math.ceil(list.length / limit)
  const index = Math.min(page, Math.max(0, pages - 1))
  function turn(n: number) {
    lens.page = n
    lens.scroll = 0
    go(n)
    reset((i) => i + 1)
  }
  function search(s: string) {
    lens.query = s
    find(s)
    turn(0)
  }
  const initial = !data.trips.length && !data.complete
  return (
    <div className="journeys-page">
      {!initial && (
        <div className="journey-toolbar">
          <div className="geo-search">
            <Search size={16} />
            <input
              aria-label="搜索旅程"
              placeholder="搜索旅程、地名和日期"
              value={query}
              onChange={(e) => search(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape' && query) {
                  search('')
                  e.stopPropagation()
                }
              }}
            />
            {query && (
              <Icon title="清空旅程搜索" onClick={() => search('')}>
                <X size={15} />
              </Icon>
            )}
          </div>
          <span>{list.length.toLocaleString()} 段</span>
          {data.complete && (
            <button className="travel-base" onClick={settings}>
              <House size={14} />
              {data.preferences.homes.length
                ? data.preferences.mode === 'auto'
                  ? '已自动排除常住地'
                  : '已排除 ' + data.preferences.homes.length + ' 个常住地'
                : '设置常住地'}{' '}
              <ChevronRight size={13} />
            </button>
          )}
          <Pager index={index} count={pages} set={turn} />
        </div>
      )}
      <Scroll key={snapshot} className="journey-scroll" lens={lens}>
        {initial ? (
          <GettingStarted geo={geo} data={data} trips map={map} />
        ) : !list.length ? (
          <div className="geo-intro">
            <Route size={34} />
            <h2>{data.trips.length ? '没有符合条件的旅程' : '还没有旅程建议'}</h2>
            {data.trips.length ? (
              <p>尝试更改年份或搜索词。</p>
            ) : (
              <>
                <p>
                  {data.preferences.homes.length
                    ? '常住范围里的照片保留在地图中。可在旅程设置里调整范围，或看看短途出行。'
                    : '还没有识别出经常居住的城市。选择常住地可以帮助区分旅行和日常拍摄。'}
                </p>
                <button className="primary" onClick={settings}>
                  调整旅程设置
                </button>
                {!data.demo && (
                  <button className="secondary" onClick={manage}>
                    查看位置索引
                  </button>
                )}
              </>
            )}
          </div>
        ) : (
          <>
            <div className="journey-deck">
              {list.slice(index * limit, index * limit + limit).map((t) => {
                const a = cover(t, photos)
                const transit = t.passages.reduce((n, s) => n + s.ids.length, 0)
                if (!a) return null
                const days =
                  t.start && t.end
                    ? Math.round((Date.parse(t.end) - Date.parse(t.start)) / 86400000) + 1
                    : 0
                return (
                  <article key={t.id} className="journey-card">
                    <button
                      className="trip-cover"
                      title={'打开相册 · ' + t.name}
                      onClick={() => album(t)}
                    >
                      <Thumb key={a.id} a={a} />
                      <span className={'trip-tag' + (t.auto ? '' : ' personal')}>
                        {t.auto ? (days > 1 ? days + ' 天' : '一日游') : '我的旅程'}
                      </span>
                      <div>
                        <strong>{t.name}</strong>
                        <span>
                          <CalendarDays size={14} />
                          {period(t)}
                        </span>
                      </div>
                    </button>
                    <div className="trip-facts">
                      <button className="trip-items" onClick={() => album(t)}>
                        看照片 · {t.ids.length.toLocaleString()} 项
                        {!!transit && (
                          <small className="on-way-count">· 途中 {transit.toLocaleString()} 项</small>
                        )}
                        {!!t.unavailable && <small>另有 {t.unavailable} 项未载入</small>}
                      </button>
                      <button
                        className="trip-route"
                        title={'查看行程与整理 · ' + t.name}
                        onClick={() => openTrip(t.id)}
                      >
                        <MapPinned size={15} />
                        {t.route.length
                          ? '看路线 · ' + t.route.length.toLocaleString() + ' 个停留点'
                          : '整理旅程'}
                        <ChevronRight size={14} />
                      </button>
                    </div>
                  </article>
                )
              })}
            </div>
            <p className="geo-note">
              点击封面回看目的地照片，途中拍摄的照片可在相册内切换查看。点击停留点查看地图或调整分组。
            </p>
          </>
        )}
      </Scroll>
    </div>
  )
}
