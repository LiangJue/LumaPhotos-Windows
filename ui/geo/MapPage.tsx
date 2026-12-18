import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Focus,
  MapPin,
  Route,
  Search,
  X,
} from 'lucide-react'
import { Icon, Thumb } from '../common'
import { fmtDate } from '../model'
import { Pager, usePage } from '../cleanModel'
import { type PlaceStore, type Point, type LocationData, type Trip, type Lens } from '../places'
import { AtlasMap, type ZoomTo } from './AtlasMap'
import { gazetteer, type Names } from './tiles'
import { GettingStarted } from './indexControl'
import { TransitList } from './Transit'
import { Itinerary, RouteToolbar, cityVisits } from './Itinerary'
import { labelOf, MiniGrid, period, placeOf, Scroll, type OpenPhotos, type Photos } from './shared'

type Props = {
  photos: Photos
  data: LocationData
  geo: PlaceStore
  lens: Lens
  year: string
  gallery: OpenPhotos
  trip?: Trip
  openTrip: (id: string) => void
  manage: () => void
  actions?: React.ReactNode
}
const timeOrder = (a: Point, b: Point) => (b.time || '').localeCompare(a.time || '')
const idsOf = (ps: Point[]) => ps.map((p) => p.id)
const countries = new Intl.DisplayNames(['zh-CN'], { type: 'region' })
const regionName = (code: string) => (/^[A-Z]{2}$/.test(code) ? countries.of(code) || code : '')
function cities(rows: Point[]) {
  const buckets = new Map<string, Point[]>()
  for (const p of rows) {
    const key = p.city ? String(p.city) : placeOf(p)
    const group = buckets.get(key)
    if (group) group.push(p)
    else buckets.set(key, [p])
  }
  return Array.from(buckets.values()).sort((a, b) => b.length - a.length)
}
function coordinates(p: Point) {
  return (
    Math.abs(p.lat).toFixed(5) +
    '° ' +
    (p.lat < 0 ? 'S' : 'N') +
    '　' +
    Math.abs(p.lon).toFixed(5) +
    '° ' +
    (p.lon < 0 ? 'W' : 'E')
  )
}
const clean = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f\s]/g, '')

export function MapPage({
  photos,
  data,
  geo,
  lens,
  year,
  gallery,
  trip,
  openTrip,
  manage,
  actions,
}: Props) {
  const [names, setNames] = useState<Names>()
  const [noNames, failed] = useState(false)
  const [query, search] = useState(lens.query || '')
  const [selected, setSelection] = useState(lens.selected)
  const [allCities, showAll] = useState(lens.allCities ?? true)
  const [chosenCity, cityFocus] = useState(lens.city)
  const [inside, setInside] = useState<string[]>()
  const [target, zoom] = useState<ZoomTo>()
  const [page, go] = useState(lens.page || 0)
  const [daily, byDay] = useState(!!lens.daily)
  const [enRoute, byRoute] = useState(!!lens.transit && !!trip?.passages.length)
  const [compact, setCompact] = useState(!!lens.compact)
  const [editing, showTools] = useState(!!lens.tools)
  const [station, setStation] = useState(lens.station)
  const rail = useRef<HTMLDivElement>(null)
  const [jump, reveal] = useState(0)
  const routeView = !!trip && !daily && !enRoute
  const cityRows = useMemo(() => (trip ? cityVisits(trip) : []), [trip])
  const route = compact ? cityRows : trip?.route
  // Keep normal journeys in one continuous timeline. Bound unusually long
  // ones to a page of lazy thumbnails, with continuous station numbers.
  const chunk = routeView ? 64 : 16
  useLayoutEffect(() => {
    if (!jump) return
    const el = rail.current?.querySelector<HTMLElement>('.geo-stop.active')
    if (el) el.scrollIntoView({ block: 'nearest' })
  }, [jump])
  const moving = useMemo(() => new Set(trip?.passages.flatMap((s) => s.ids)), [trip])
  const [snapshot, resetPanel] = useState(0)
  useEffect(() => {
    let live = true
    gazetteer()
      .then((v) => {
        if (live) setNames(v)
      })
      .catch(() => {
        if (live) failed(true)
      })
    return () => {
      live = false
    }
  }, [])
  const words = useMemo(() => {
    const result = new Map<number, string>()
    if (names && query) {
      const used = new Set(data.points.flatMap((p) => [p.city, p.areaId]))
      for (const c of names.cities) if (used.has(c[4])) result.set(c[4], clean(c[5]))
      for (const k of used)
        if (k && names.hierarchy.cities[k]) result.set(k, clean(names.hierarchy.cities[k][2]))
    }
    return result
  }, [names, data.points, !!query])
  const { points, byId, stops, unplaced, captions } = useMemo(() => {
    const stops = new Map<string, number>()
    const captions = new Map<string, string>()
    const unplaced: string[] = []
    let points: Point[] = []
    if (trip) {
      const all = new Map(data.points.map((p) => [p.id, p]))
      route?.forEach((s, i) => {
        const detail = s.nearby || (s.districts?.length === 1 ? s.districts[0] : '')
        const short = detail.split(' · ').at(-1) + (s.nearby ? '附近' : '')
        for (const id of s.ids) {
          stops.set(id, i + 1)
          // A reference near the middle photo is not an address for every
          // pin spread across a wider stop.
          const p = all.get(id)
          if (
            detail &&
            !compact &&
            p &&
            (!s.nearby || (Math.abs(p.lat - s.lat) < 0.006 && Math.abs(p.lon - s.lon) < 0.008))
          )
            captions.set(id, short)
        }
      })
      for (const id of trip.ids) {
        if (moving.has(id)) continue
        const p = all.get(id)
        if (p) points.push(p)
        else unplaced.push(id)
      }
    } else {
      const q = clean(query)
      const cache = new Map<number, boolean>()
      points = data.points
        .filter((p) => {
          if (year && (year === 'unknown' ? !!p.time : !p.time?.startsWith(year))) return false
          if (!q) return true
          if (p.district && clean(p.district).includes(q)) return true
          if (p.areaId && words.get(p.areaId)?.includes(q)) return true
          if (p.city && cache.has(p.city)) return cache.get(p.city)
          const match =
            clean(placeOf(p) + ' ' + p.country + ' ' + regionName(p.country)).includes(q) ||
            !!(p.city && words.get(p.city)?.includes(q))
          if (p.city) cache.set(p.city, match)
          return match
        })
        .sort(timeOrder)
    }
    const byId = new Map(points.map((p) => [p.id, p]))
    return { points, byId, stops, unplaced, captions }
  }, [data, year, query, trip, words, moving, route, compact])
  const viewport = useMemo(() => {
    const ids = new Set(inside)
    return inside ? points.filter((p) => ids.has(p.id)) : points
  }, [inside, points])
  const scope = allCities || query ? points : viewport
  const groups = useMemo(() => cities(scope), [scope])
  const selection = useMemo(
    () =>
      chosenCity
        ? points.filter((p) => p.city === chosenCity)
        : selected?.map((id) => byId.get(id)).filter((p): p is Point => !!p) || [],
    [selected, byId, points, chosenCity]
  )
  const region = selection.length ? selection : scope
  const current = (routeView && station ? stops.get(station) || 0 : 0) - 1
  const focusIds = route?.[current]?.ids
  const active = useMemo(() => new Set(focusIds || idsOf(selection)), [selection, focusIds])
  const linked = useMemo(() => {
    if (trip || !active.size) return []
    return data.trips.filter((t) => t.stops.some((s) => s.ids.some((k) => active.has(k))))
  }, [data.trips, active, trip])
  const related = usePage((selected?.[0] || '') + ':' + selected?.length, linked.length, 8)
  const nearby = useMemo(() => {
    const p = selection[0]
    if (!p?.city || !selection.every((o) => o.city === p.city)) return []
    return points.filter((o) => o.city === p.city)
  }, [selection, points])
  const days = useMemo(() => {
    const dates = new Map<string, string[]>()
    if (trip) {
      trip.ids.forEach((id, i) => {
        if (moving.has(id)) return
        const day = i >= trip.ids.length - trip.undated ? '' : photos.get(id)?.date.slice(0, 10) || ''
        const row = dates.get(day)
        if (row) row.push(id)
        else dates.set(day, [id])
      })
    }
    return [...dates]
  }, [trip, photos, moving])
  const limit = trip
    ? enRoute
      ? trip.passages.length
      : daily
        ? days.length
        : route?.length || 0
    : groups.length
  const pages = Math.ceil(limit / chunk)
  const cursor = Math.min(page, Math.max(0, pages - 1))
  const first = cursor * chunk
  const changePage = (i: number) => {
    go(i)
    lens.page = i
    lens.scroll = 0
    resetPanel((x) => x + 1)
  }
  function highlight(id?: string) {
    lens.station = id
    setStation(id)
  }
  function focusStop(index: number, rows = route, anchor?: string) {
    const s = rows?.[index]
    lens.city = undefined
    cityFocus(undefined)
    lens.selected = undefined
    setSelection(undefined)
    highlight(s ? anchor || s.ids[0] : undefined)
    if (s) {
      const next = Math.floor(index / chunk)
      if (next !== cursor) changePage(next)
      zoom({ points: s.ids.map((id) => byId.get(id)!), max: 14 })
      reveal((n) => n + 1)
    } else {
      zoom({ points })
    }
  }
  function switchRoute(grouped: boolean) {
    if (compact === grouped || !trip) return
    const rows = grouped ? cityRows : trip.route
    lens.compact = grouped
    setCompact(grouped)
    if (station)
      focusStop(
        rows.findIndex((s) => s.ids.includes(station)),
        rows,
        station
      )
    else if (cursor) changePage(0)
    else if (lens.scroll)
      rail.current?.querySelector('.route-itinerary')?.scrollIntoView({ block: 'start' })
  }
  function choose(list: Point[], max = 13, city = false) {
    highlight()
    if (trip && enRoute && list.length) {
      lens.transit = false
      byRoute(false)
    }
    lens.city = city ? list[0]?.city || undefined : undefined
    cityFocus(lens.city)
    const ids = list.length ? idsOf(list) : undefined
    lens.selected = ids
    setSelection(ids)
    if (list.length) zoom({ points: list, max })
    const stop = list.length
      ? daily
        ? days.findIndex(([, ids]) => ids.includes(list[0].id)) + 1
        : stops.get(list[0].id)
      : undefined
    changePage(stop ? Math.floor((stop - 1) / chunk) : 0)
  }
  function find(s: string) {
    lens.query = s
    search(s)
    choose([])
  }
  const hasLocation = !!data.points.length
  const overview = !trip && !selection.length
  const title = selection.length
    ? labelOf(selection)
    : query
      ? '搜索结果'
      : allCities
        ? '全部拍摄地'
        : '地图范围内'
  const results = idsOf(region)
  const openAll = () =>
    gallery(trip?.name || title, trip ? trip.ids : results, undefined, !!trip, trip?.id)
  const pagination = (
    <Pager index={cursor} count={pages} set={routeView ? (n) => focusStop(n * chunk) : changePage} />
  )
  const viewing = trip ? trip.ids : results
  return (
    <div className={'geo-workspace' + (trip ? ' on-trip' : '')}>
      <AtlasMap
        photos={photos}
        points={points}
        lens={lens}
        names={names}
        target={target}
        stops={trip ? stops : undefined}
        captions={routeView ? captions : undefined}
        visit={routeView ? (n) => focusStop(n - 1) : undefined}
        current={current + 1}
        selected={active}
        choose={(p) =>
          choose(
            p,
            Math.min(
              18,
              Math.max(p.length > 1 ? 14 : 11, (lens.center?.zoom || 1) + (p.length > 1 ? 2 : 0))
            )
          )
        }
        reset={() => (routeView && !selected ? highlight() : choose([]))}
        visible={setInside}
      />
      <aside className="geo-rail">
        {!trip && hasLocation && (
          <div className="geo-search">
            <Search size={16} />
            <input
              placeholder="搜索城市或区县"
              aria-label="搜索拍过的城市"
              value={query}
              onChange={(e) => find(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && points.length) {
                  if (groups.length === 1) choose(points, 13, true)
                  else zoom({ points })
                }
                if (e.key === 'Escape' && query) {
                  find('')
                  e.stopPropagation()
                }
              }}
            />
            {query && (
              <Icon title="清除地点搜索" onClick={() => find('')}>
                <X size={15} />
              </Icon>
            )}
          </div>
        )}
        {overview && hasLocation && !query && (
          <div className="segdark city-scope">
            <button
              className={allCities ? 'chosen' : ''}
              onClick={() => {
                showAll(true)
                lens.allCities = true
                changePage(0)
              }}
            >
              全部城市
            </button>
            <button
              className={!allCities ? 'chosen' : ''}
              onClick={() => {
                showAll(false)
                lens.allCities = false
                changePage(0)
              }}
            >
              地图范围内
            </button>
          </div>
        )}
        {routeView && route && route.length > 0 && (
          <RouteToolbar
            route={route}
            current={current}
            compact={compact}
            focus={focusStop}
            mode={switchRoute}
          />
        )}
        <Scroll key={snapshot} lens={lens} className="geo-rail-content">
          {noNames && <p className="geo-note">离线地名加载失败，仍可查看拍摄点。</p>}
          {!trip && !hasLocation && !data.complete ? (
            <GettingStarted geo={geo} data={data} />
          ) : !trip && !hasLocation ? (
            <div className="geo-intro">
              <MapPin size={29} />
              <h2>暂时没有拍摄点</h2>
              <p>
                已检查 {data.checked.toLocaleString()} 项。其中 {data.missing.length.toLocaleString()}{' '}
                项没有可用位置，{data.errors.length.toLocaleString()} 项读取失败。
              </p>
              <button className="secondary" onClick={manage}>
                查看位置索引
              </button>
            </div>
          ) : (
            <>
              {trip ? (
                <>
                  <div className="trip-heading">
                    <span className="geo-eyebrow">{trip.auto ? '自动建议' : '我的旅程'}</span>
                    <button
                      className="trip-organize"
                      aria-expanded={editing}
                      onClick={() => {
                        lens.tools = !editing
                        showTools(!editing)
                      }}
                    >
                      整理旅程 <ChevronDown size={14} />
                    </button>
                  </div>
                  <h2 className="trip-name">{trip.name}</h2>
                  <p className="geo-note trip-summary">
                    <span>{period(trip)}</span>
                    <span>共 {trip.ids.length.toLocaleString()} 项</span>
                    {moving.size > 0 && <span>途中 {moving.size.toLocaleString()} 项</span>}
                  </p>
                  {editing && actions}
                  {trip.unavailable > 0 && (
                    <p className="geo-note">
                      {trip.unavailable} 项未载入或已移入最近删除。重新接入或恢复后可见。
                    </p>
                  )}
                </>
              ) : (
                <>
                  {!overview && (
                    <button className="geo-show-region" onClick={() => choose([])}>
                      <ChevronLeft size={15} />
                      返回地点列表
                    </button>
                  )}
                  <div className="geo-row-heading">
                    <h2>{title}</h2>
                    <span>{results.length.toLocaleString()} 项</span>
                  </div>
                </>
              )}
              {viewing.length > 0 && (
                <button className="geo-link open-geo-photos" onClick={openAll}>
                  {trip ? '按时间查看全部照片' : '查看全部 ' + results.length.toLocaleString() + ' 项'}{' '}
                  <ArrowRight size={16} />
                </button>
              )}
              {selection.length > 0 && (
                <>
                  {trip && (
                    <div className="geo-row-heading">
                      <strong>{labelOf(selection)}</strong>
                      <button className="geo-link" onClick={() => choose([])}>
                        收起
                      </button>
                    </div>
                  )}
                  <MiniGrid
                    title={labelOf(selection)}
                    ids={idsOf(selection)}
                    photos={photos}
                    gallery={gallery}
                    chrono={!!trip}
                  />
                  {selection[0]?.district &&
                    selection.every(
                      (p) => p.district === selection[0].district && p.city === selection[0].city
                    ) && (
                      <p className="geo-note geo-district">
                        {selection[0].place} · {selection[0].district}
                      </p>
                    )}
                  {selection.length === 1 && (
                    <p className="geo-coords">
                      {data.demo ? '模拟坐标' : selection[0].via === 'movie' ? '视频记录' : '照片记录'}
                      <br />
                      {coordinates(selection[0])}
                      {!selection[0].time && (
                        <>
                          <br />
                          没有可靠拍摄时间
                        </>
                      )}
                    </p>
                  )}
                  {nearby.length > selection.length && (
                    <button className="geo-link geo-nearby" onClick={() => choose(nearby, 13, true)}>
                      同城全部 {nearby.length.toLocaleString()} 项 <Focus size={15} />
                    </button>
                  )}
                  {linked.length > 0 && (
                    <>
                      <h4>相关旅程</h4>
                      {linked.slice(related.first, related.first + 8).map((t) => (
                        <button key={t.id} className="place-result" onClick={() => openTrip(t.id)}>
                          <Route size={17} />
                          <span>
                            {t.name}
                            <small>{period(t)}</small>
                          </span>
                          <ChevronRight size={15} />
                        </button>
                      ))}
                      {related.pager}
                    </>
                  )}
                </>
              )}
              {trip ? (
                <div className="geo-stops" ref={rail}>
                  <div className="segdark day-toggle">
                    <button
                      className={!daily && !enRoute ? 'chosen' : ''}
                      onClick={() => {
                        lens.transit = false
                        byRoute(false)
                        lens.daily = false
                        byDay(false)
                        changePage(0)
                      }}
                    >
                      停留点 · {route?.length || 0}
                    </button>
                    <button
                      className={daily && !enRoute ? 'chosen' : ''}
                      onClick={() => {
                        lens.transit = false
                        byRoute(false)
                        highlight()
                        lens.daily = true
                        byDay(true)
                        changePage(0)
                      }}
                    >
                      按日期
                    </button>
                    {moving.size > 0 && (
                      <button
                        className={'show-transit' + (enRoute ? ' chosen' : '')}
                        onClick={() => {
                          lens.transit = true
                          byRoute(true)
                          highlight()
                          lens.city = undefined
                          cityFocus(undefined)
                          lens.selected = undefined
                          setSelection(undefined)
                          changePage(0)
                        }}
                      >
                        途中 · {moving.size.toLocaleString()}
                      </button>
                    )}
                  </div>
                  {enRoute ? (
                    <>
                      <TransitList
                        visits={trip.passages.slice(first, first + chunk)}
                        all={data.points}
                        photos={photos}
                        gallery={gallery}
                      />
                      {pagination}
                    </>
                  ) : daily ? (
                    <div className="trip-days">
                      {days.slice(first, first + chunk).map(([date, ids]) => {
                        const stops = ids.map((id) => byId.get(id)).filter((p): p is Point => !!p)
                        const name = date ? fmtDate(date) : '日期未知'
                        const labels = [...new Set(stops.map((p) => p.place).filter(Boolean))].join(
                          ' · '
                        )
                        return (
                          <div className="trip-day" key={date}>
                            <div className="geo-row-heading">
                              <button
                                className="geo-link"
                                onClick={() => gallery(name, ids, undefined, true)}
                              >
                                {name} · {ids.length.toLocaleString()} 项 <ChevronRight size={13} />
                              </button>
                              {!!stops.length && (
                                <Icon title={'定位到' + name} onClick={() => choose(stops)}>
                                  <Focus size={16} />
                                </Icon>
                              )}
                            </div>
                            <p className="geo-note">
                              {labels || (!stops.length ? '没有已定位的照片' : '已记录坐标')}
                              {!!stops.length && ids.length > stops.length
                                ? ' · 另有 ' + (ids.length - stops.length) + ' 项未定位'
                                : ''}
                            </p>
                            <MiniGrid
                              title={name}
                              ids={ids}
                              photos={photos}
                              gallery={gallery}
                              limit={6}
                              chrono
                            />
                          </div>
                        )
                      })}
                      {pagination}
                    </div>
                  ) : (
                    <>
                      <Itinerary
                        route={route || []}
                        unknown={trip.undatedStops}
                        first={first}
                        size={chunk}
                        current={current}
                        compact={compact}
                        points={byId}
                        photos={photos}
                        gallery={gallery}
                        focus={focusStop}
                        locateUnknown={(s) => choose(s.ids.map((id) => byId.get(id)!))}
                      />
                      {pagination}
                      {!!unplaced.length && (
                        <>
                          <h4>未标在地图上 · {unplaced.length} 项</h4>
                          <MiniGrid
                            title={trip.name}
                            ids={unplaced}
                            photos={photos}
                            gallery={gallery}
                            limit={3}
                            chrono
                          />
                        </>
                      )}
                    </>
                  )}
                </div>
              ) : overview ? (
                <div className="geo-regions">
                  {results.length > 0 ? (
                    <>
                      <h4>{query ? '匹配的拍摄地' : '附近城市与拍摄点'}</h4>
                      {groups.slice(first, first + chunk).map((row) => (
                        <button
                          key={row[0].id}
                          className="place-result"
                          onClick={() => choose(row, 13, !!(query || allCities))}
                        >
                          <span className="geo-print">
                            {photos.has(row[0].id) && <Thumb a={photos.get(row[0].id)!} />}
                          </span>
                          <span>
                            {placeOf(row[0])}
                            <small>
                              {row.length.toLocaleString()} 项
                              {regionName(row[0].country) ? ' · ' + regionName(row[0].country) : ''}
                              {data.preferences.homes.some((c) => c.id === row[0].city)
                                ? ' · 常住地'
                                : ''}
                            </small>
                          </span>
                          <ChevronRight size={16} />
                        </button>
                      ))}
                      {pagination}
                      <p className="geo-note">地名按附近城市估算。点击地图上的照片可放大查看。</p>
                    </>
                  ) : (
                    <>
                      <p className="geo-note">
                        {query
                          ? '没有匹配的拍摄地。可尝试其他地名或更改年份。'
                          : '当前范围没有拍摄点，拖动地图或缩小查看。'}
                      </p>
                      <button
                        className="mini"
                        onClick={() => {
                          if (query) find('')
                          else zoom({ points })
                        }}
                      >
                        {query ? '清除搜索' : '显示全部地点'}
                      </button>
                    </>
                  )}
                </div>
              ) : null}
            </>
          )}
        </Scroll>
      </aside>
    </div>
  )
}
