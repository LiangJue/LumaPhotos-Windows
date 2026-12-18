import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Focus, Plus, Minus, Info } from 'lucide-react'
import * as L from 'leaflet'
import { Icon, Modal, Thumb } from '../common'
import type { Item } from '../model'
import type { Lens, Point } from '../places'
import { fit, layout, OfflineLayer, regionalNames, type Areas, type Names } from './tiles'
import 'leaflet/dist/leaflet.css'
import './atlas.css'

export type ZoomTo = { points: Point[]; max?: number }
type Props = {
  points: Point[]
  photos: Map<string, Item>
  names?: Names
  lens: Lens
  target?: ZoomTo
  stops?: Map<string, number>
  captions?: Map<string, string>
  current?: number
  visit?: (number: number) => void
  selected: Set<string>
  choose: (points: Point[]) => void
  reset: () => void
  visible: (ids: string[]) => void
}
export function AtlasMap(props: Props) {
  const root = useRef<HTMLDivElement>(null)
  const overlay = useRef<HTMLDivElement>(null)
  const scene = useRef<L.Map | null>(null)
  const repaint = useRef(() => {})
  const latest = useRef(props)
  latest.current = props
  const [layer, draw] = useState<ReturnType<typeof layout>>()
  const areas = useRef<Areas | undefined>(undefined)
  const previousCount = useRef(props.points.length)
  const [failed, failure] = useState(false)
  const [info, about] = useState(false)
  const { points, photos, names, selected, choose, stops, target, lens } = props
  useLayoutEffect(() => {
    const map = L.map(root.current!, {
      attributionControl: false,
      zoomControl: false,
      minZoom: 1,
      maxZoom: 18,
      zoomAnimation: false,
      fadeAnimation: false,
      markerZoomAnimation: false,
      scrollWheelZoom: true,
      wheelPxPerZoomLevel: 100,
      inertia: true,
      keyboard: true,
      boxZoom: true,
    })
    scene.current = map
    const manual = () => {
      lens.moved = true
    }
    map.on('dragstart boxzoomstart', manual)
    const container = map.getContainer()
    container.addEventListener('wheel', manual, { passive: true })
    container.addEventListener('keydown', manual)
    container.addEventListener('dblclick', manual)
    const base = new OfflineLayer().addTo(map)
    base.on('tileerror', () => failure(true))
    L.control.scale({ imperial: false, position: 'bottomleft', maxWidth: 105 }).addTo(map)
    if (lens.center) {
      const { lat, lon, zoom } = lens.center
      map.setView([lat, lon], zoom, { animate: false })
    } else fit(map, points)
    let anchor = map.getCenter()
    const render = () => {
      const data = latest.current
      anchor = map.getCenter()
      const next = layout(map, data.points, data.names, areas.current, data.captions)
      data.lens.center = { lat: anchor.lat, lon: anchor.lng, zoom: next.z }
      if (overlay.current) {
        overlay.current.style.transform = ''
        overlay.current.style.visibility = ''
      }
      draw(next)
      data.visible(next.onScreen)
    }
    repaint.current = render
    map.on('move', () => {
      if (overlay.current) {
        const delta = map.latLngToContainerPoint(anchor).subtract(map.getSize().divideBy(2)).round()
        overlay.current.style.transform = 'translate(' + delta.x + 'px,' + delta.y + 'px)'
      }
    })
    map.on('zoomstart', () => {
      if (overlay.current) overlay.current.style.visibility = 'hidden'
    })
    map.on('moveend', render)
    const resize = new ResizeObserver(() => {
      map.invalidateSize({ pan: true, animate: false })
      render()
    })
    resize.observe(root.current!)
    return () => {
      resize.disconnect()
      base.off('tileerror')
      container.removeEventListener('wheel', manual)
      container.removeEventListener('keydown', manual)
      container.removeEventListener('dblclick', manual)
      map.remove()
      scene.current = null
    }
  }, [lens])
  useLayoutEffect(() => {
    if (points.length > previousCount.current && scene.current && !lens.query && !lens.moved)
      fit(scene.current, points)
    previousCount.current = points.length
    repaint.current()
  }, [points, names, lens, props.captions])
  const detailed = !!layer && layer.z >= 9
  useEffect(() => {
    let active = true
    if (detailed && !areas.current)
      regionalNames()
        .then((value) => {
          if (active) {
            areas.current = value
            repaint.current()
          }
        })
        .catch(() => {
          if (active) failure(true)
        })
    return () => {
      active = false
    }
  }, [detailed])
  useEffect(() => {
    if (target && scene.current) {
      lens.moved = true
      fit(scene.current, target.points, target.max)
    }
  }, [target])
  const z = layer?.z || 1
  // Each visit gets one number at this zoom level. Multiple visits to the
  // same pin keep their own numbers, even when their pictures overlap.
  const stopNumbers = useMemo(() => {
    const best = new Map<number, { key: string; count: number }>()
    const numbers = new Map<string, number[]>()
    if (stops && layer) {
      for (const { points: group } of layer.pins) {
        const totals = new Map<number, number>()
        for (const p of group) {
          const number = stops.get(p.id)
          if (number) totals.set(number, (totals.get(number) || 0) + 1)
        }
        for (const [number, count] of totals) {
          if (count > (best.get(number)?.count || 0)) best.set(number, { key: group[0].id, count })
        }
      }
      for (const [number, { key }] of best) {
        const row = numbers.get(key)
        if (row) row.push(number)
        else numbers.set(key, [number])
      }
      for (const row of numbers.values()) row.sort((a, b) => a - b)
    }
    return numbers
  }, [layer, stops])
  return (
    <div className="atlas">
      <div
        className="atlas-canvas"
        ref={root}
        aria-label="离线照片地图，可用滚轮缩放和拖动浏览"
        role="region"
        data-level={z}
      />
      <div
        className="atlas-overlay"
        ref={overlay}
        onWheel={(e) => {
          // Photo buttons live above the map so keyboard users can reach them.
          // Scrolling over a cover should zoom at the same cursor location.
          const { clientX, clientY, deltaX, deltaY, deltaMode } = e
          scene.current?.getContainer().dispatchEvent(
            new WheelEvent('wheel', {
              clientX,
              clientY,
              deltaX,
              deltaY,
              deltaMode,
              bubbles: true,
              cancelable: true,
            })
          )
        }}
      >
        {layer?.annotations.map((a) => (
          <span
            key={a.x + ':' + a.y}
            className={
              'atlas-label' +
              (a.water ? ' sea country' : a.country ? ' country' : a.major ? ' major' : '')
            }
            style={{ left: a.x, top: a.y }}
          >
            {a.text}
          </span>
        ))}
        {layer?.pins.map(({ x, y, points: group, caption, shift }) => {
          const first = group[0]
          const a = photos.get(first.id)
          if (!a) return null
          const name =
            first.place && group.every((p) => p.city === first.city)
              ? first.place + '附近'
              : caption || '拍摄地点'
          const count = group.length
          const numbers = stopNumbers.get(first.id) || []
          const active = !!selected.size && group.some((p) => selected.has(p.id))
          const at = numbers.indexOf(props.current || 0)
          const next = numbers[at + 1] || numbers[0]
          const badge = numbers.length <= 2 ? numbers.join(' · ') : (numbers[at] || numbers[0]) + '+'
          const goTo = props.visit && next && next !== props.current ? next : undefined
          const hint = goTo ? ' · 定位到第 ' + goTo + ' 站' : ''
          const cover = active ? group.find((p) => selected.has(p.id)) : undefined
          return (
            <button
              key={first.id}
              className={'atlas-pin' + (active ? ' lit' : '') + (y < 86 ? ' flip' : '')}
              style={{ left: x, top: y, '--shift': shift + 'px' } as React.CSSProperties}
              title={name + ' · ' + count.toLocaleString() + ' 项' + hint}
              aria-label={name + ' ' + count.toLocaleString() + ' 项' + hint}
              onClick={() => (goTo ? props.visit?.(goTo) : choose(group))}
            >
              <span className="map-bubble">
                <span className="map-print">
                  <Thumb a={cover ? photos.get(cover.id) || a : a} priority />
                </span>
                {count > 1 && <b>{count.toLocaleString()}</b>}
                {numbers.length > 0 && <i>{badge}</i>}
              </span>
              <span className="pin-dot" />
              {caption && <span className="pin-caption">{caption}</span>}
            </button>
          )
        })}
      </div>
      <div className="atlas-tools">
        <Icon
          title="显示全部地点"
          onClick={() => {
            lens.moved = false
            if (scene.current) fit(scene.current, points)
            props.reset()
          }}
        >
          <Focus size={19} />
        </Icon>
        <Icon
          title="放大地图"
          disabled={z === 18}
          onClick={() => {
            lens.moved = true
            scene.current?.zoomIn()
          }}
        >
          <Plus size={18} />
        </Icon>
        <Icon
          title="缩小地图"
          disabled={z === 1}
          onClick={() => {
            lens.moved = true
            scene.current?.zoomOut()
          }}
        >
          <Minus size={18} />
        </Icon>
      </div>
      {failed && <div className="atlas-error">部分离线底图无法加载，仍可浏览拍摄点。</div>}
      <div className="atlas-credit">
        <span>{z > 8 ? '区域底图 · 无街道细节' : '离线区域图'}</span>
        <button onClick={() => about(true)} title="关于底图和地名">
          Natural Earth · GeoNames CC BY 4.0 <Info size={12} />
        </button>
      </div>
      {info &&
        createPortal(
          <Modal caption="关于离线地图" close={() => about(false)} className="geo-dialog atlas-about">
            <p>
              蓝点标记媒体记录的坐标。缩小时，相邻项目放在同一封面下，位置取自其中一项。放大可继续分开查看。
            </p>
            <p>
              地名按附近居民点估算，可能跨区。底图显示部分道路和水域，放大后便于分辨拍摄点。高纬度超出投影范围的点靠地图边缘显示。
            </p>
            <p>
              陆地、水系、道路、界线和部分地名来自 Natural Earth 的公共领域数据。地名另含 GeoNames
              数据，按 CC BY 4.0 授权，已筛选、译名匹配和分级。地图由 Leaflet
              绘制。来源和许可网址见使用指南。
            </p>
          </Modal>,
          document.body
        )}
    </div>
  )
}
