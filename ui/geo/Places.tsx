import { useMemo, useState } from 'react'
import { Database, MapPinned, Plus, Route, ShieldCheck, SlidersHorizontal } from 'lucide-react'
import { captureDay, page, type View } from '../browse'
import { Spinner } from '../common'
import type { AlbumStore } from '../albums'
import type { PlaceStore } from '../places'
import type { Notify } from '../model'
import { type OpenPhotos, type Photos } from './shared'
import { MapPage } from './MapPage'
import { Trips } from './Trips'
import { TripActions, TripEditor, type Task } from './TripEditor'
import { IndexDialog, Progress } from './indexControl'
import { TravelSettings } from './TravelSettings'
import { TransitEditor } from './Transit'
import './places.css'

type Props = {
  view: View
  geo: PlaceStore
  albums: AlbumStore
  photos: Photos
  notify: Notify
  open: (v: View) => void
  replace: (v: View) => void
  back: () => void
  gallery: OpenPhotos
  previous?: View
}

export default function Places({
  view,
  geo,
  albums,
  photos,
  notify,
  open,
  replace,
  back,
  gallery,
  previous,
}: Props) {
  const { data, work, memory } = geo
  const [showIndex, manage] = useState(false)
  const [task, edit] = useState<Task>()
  const [settings, configure] = useState(false)
  const [epoch, remount] = useState(0)
  const atlas = view.source === 'map'
  const detail = !atlas && !!view.value
  const trip = detail ? data?.trips.find((t) => t.id === view.value) : undefined
  if (detail && view.value !== memory.current.tripKey) {
    memory.current.tripKey = view.value
    memory.current.itinerary = {}
  }
  const lens = atlas ? memory.current.atlas : detail ? memory.current.itinerary : memory.current.trips
  const years = useMemo(() => {
    const set = new Set<string>()
    if (!data || detail) return []
    if (atlas) {
      for (const p of data.points) set.add(p.time?.slice(0, 4) || 'unknown')
    } else {
      for (const t of data.trips) {
        if (!t.start) set.add('unknown')
        for (const id of t.ids) {
          const a = photos.get(id)
          const y = a && captureDay(a).slice(0, 4)
          if (y) set.add(y)
        }
      }
    }
    const unknown = set.delete('unknown')
    return [...[...set].sort().reverse(), ...(unknown ? ['unknown'] : [])]
  }, [data, detail, atlas, photos])
  const year = years.includes(lens.year || '') ? lens.year! : ''
  if (!data || geo.error)
    return (
      <div className="no-result">
        {geo.error ? (
          <>
            <p>{geo.error}</p>
            <button className="secondary" onClick={() => geo.refresh(true)}>
              重新读取
            </button>
          </>
        ) : (
          <Spinner label="正在读取本机位置索引" />
        )}
      </div>
    )
  function pickYear(value: string) {
    lens.year = value
    lens.center = undefined
    lens.moved = false
    lens.selected = undefined
    lens.city = undefined
    lens.page = 0
    lens.scroll = 0
    remount((n) => n + 1)
  }
  const blocked = !!work.active || geo.busy
  const index = () => manage(true)
  const openTrip = (id: string) => open(page('trips', id))
  const boardKey = view.source + view.value + ':' + epoch
  function switchTab(which: 'map' | 'trips') {
    if (detail && previous?.source === which && !previous.value) back()
    else if (detail && which === 'map') open(page('map'))
    else if (detail || view.source !== which) replace(page(which))
  }
  return (
    <section className="places">
      <div className="geo-bar">
        <div className="segdark">
          <button
            className={atlas ? 'chosen' : ''}
            aria-pressed={atlas}
            onClick={() => switchTab('map')}
          >
            <MapPinned size={16} />
            地图
          </button>
          <button
            className={!atlas ? 'chosen' : ''}
            aria-pressed={!atlas}
            onClick={() => switchTab('trips')}
          >
            <Route size={16} />
            {detail ? '所有旅程' : '旅程'}
          </button>
        </div>
        {!detail && (
          <select
            aria-label="拍摄年份"
            className="clean-input geo-year"
            value={year}
            onChange={(e) => pickYear(e.target.value)}
          >
            <option value="">全部年份</option>
            {years.map((y) => (
              <option key={y} value={y}>
                {y === 'unknown' ? '日期未知' : y + '年'}
              </option>
            ))}
          </select>
        )}
        <span className="grow" />
        {data.demo ? (
          <span className="geo-demo">体验图库 · 模拟地点</span>
        ) : (
          <>
            <span className="geo-offline">
              <ShieldCheck size={14} />
              仅在本机处理
            </span>
            <button className="mini geo-manage" onClick={index}>
              <Database size={15} />
              位置索引
              <small>
                {data.checked.toLocaleString()} / {data.total.toLocaleString()}
              </small>
              {!!data.errors.length && (
                <span className="geo-errors">失败 {data.errors.length.toLocaleString()}</span>
              )}
            </button>
          </>
        )}
        {!atlas && !detail && (
          <button className="mini trip-preferences" onClick={() => configure(true)} disabled={blocked}>
            <SlidersHorizontal size={15} />
            旅程设置
          </button>
        )}
        {!atlas && !detail && (
          <button
            className="mini trip-new"
            onClick={() => edit('create')}
            disabled={blocked || !photos.size}
          >
            <Plus size={15} />
            新建旅程
          </button>
        )}
      </div>
      <Progress geo={geo} />

      {atlas || trip ? (
        <MapPage
          key={boardKey}
          geo={geo}
          data={data}
          lens={lens}
          photos={photos}
          year={year}
          gallery={gallery}
          trip={trip}
          openTrip={openTrip}
          manage={index}
          actions={
            trip && (
              <TripActions
                trip={trip}
                edit={edit}
                blocked={blocked}
                canMerge={data.trips.some((t) => t.id !== trip.id && !t.unavailable)}
              />
            )
          }
        />
      ) : detail ? (
        <div className="no-result">
          <h2>旅程已更新</h2>
          <p>继续读取位置或调整照片后，建议可能重新分组。</p>
          <button className="secondary" onClick={back}>
            返回
          </button>
        </div>
      ) : (
        <Trips
          key={boardKey}
          data={data}
          geo={geo}
          lens={lens}
          year={year}
          photos={photos}
          openTrip={openTrip}
          manage={index}
          map={() => switchTab('map')}
          album={(t) =>
            gallery(t.name, t.ids, undefined, true, t.id, t.passages.length ? 'stays' : 'all')
          }
          settings={() => configure(true)}
        />
      )}
      {settings && (
        <TravelSettings
          geo={geo}
          pref={data.preferences}
          close={() => configure(false)}
          saved={() => {
            configure(false)
            memory.current.trips = {}
            remount((n) => n + 1)
          }}
          notify={notify}
        />
      )}
      {showIndex && !data.demo && (
        <IndexDialog
          geo={geo}
          data={data}
          close={() => manage(false)}
          gallery={(name, ids) => {
            manage(false)
            gallery(name, ids)
          }}
          cleared={() => {
            manage(false)
            remount((n) => n + 1)
            if (detail) back()
            notify('本机位置索引已清除，原片未改动')
          }}
        />
      )}
      {task === 'classify' && trip && (
        <TransitEditor
          trip={trip}
          geo={geo}
          photos={photos}
          close={() => edit(undefined)}
          saved={(id) => {
            edit(undefined)
            memory.current.itinerary = {}
            replace(page('trips', id))
            remount((n) => n + 1)
            notify('已更新停留点，途中照片仍保留在相册中')
          }}
        />
      )}
      {task && task !== 'classify' && (trip || task === 'create') && (
        <TripEditor
          task={task}
          photos={photos}
          data={data}
          geo={geo}
          trip={trip}
          albums={albums}
          notify={notify}
          close={() => edit(undefined)}
          change={(key) => {
            edit(undefined)
            if (!key) back()
            else if (!detail) openTrip(key)
            else {
              memory.current.itinerary = {}
              replace(page('trips', key))
              remount((n) => n + 1)
            }
          }}
        />
      )}
    </section>
  )
}
