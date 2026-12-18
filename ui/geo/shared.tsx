import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { ArrowUpRight } from 'lucide-react'
import { Thumb } from '../common'
import { fmtDate, type Item } from '../model'
import type { Trip, Point, Lens } from '../places'

export type OpenPhotos = (
  label: string,
  ids: string[],
  first?: string,
  chronological?: boolean,
  tripId?: string,
  part?: 'all' | 'stays' | 'transit'
) => void
export type Photos = Map<string, Item>
export function period(t: Trip) {
  if (!t.start) return '拍摄日期未知'
  if (t.start === t.end) return fmtDate(t.start)
  return fmtDate(t.start) + ' – ' + fmtDate(t.end, t.start.slice(0, 4) === t.end.slice(0, 4))
}
export function placeOf(p: Point) {
  return p.place || p.lat.toFixed(2) + '°, ' + p.lon.toFixed(2) + '°'
}
export function labelOf(points: Point[]) {
  const first = points[0]
  if (!first) return '地图范围'
  if (points.every((p) => p.city === first.city && p.place)) return first.place + '附近'
  if (points.length === 1) return placeOf(first)
  return '所选拍摄点'
}
export function Scroll({
  lens,
  children,
  className,
}: {
  lens: Lens
  children: ReactNode
  className: string
}) {
  const el = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (el.current) el.current.scrollTop = lens.scroll || 0
  }, [lens])
  return (
    <div
      className={className}
      ref={el}
      onScroll={(e) => {
        lens.scroll = e.currentTarget.scrollTop
      }}
    >
      {children}
    </div>
  )
}
export function MiniGrid({
  title,
  ids,
  photos,
  gallery,
  limit = 9,
  chrono = false,
  spread = false,
}: {
  title: string
  ids: string[]
  photos: Photos
  gallery: OpenPhotos
  limit?: number
  chrono?: boolean
  spread?: boolean
}) {
  const preview =
    spread && ids.length > limit && limit > 1
      ? Array.from({ length: limit }, (_, i) => ids[Math.round((i * (ids.length - 1)) / (limit - 1))])
      : ids.slice(0, limit)
  return (
    <div className="geo-grid">
      {preview.map((id, i) => {
        const a = photos.get(id)
        if (!a) return null
        const more = i === limit - 1 && ids.length > limit
        return (
          <button
            key={id}
            title={more ? '查看全部 ' + ids.length + ' 项' : a.name}
            className="geo-print"
            onClick={() => gallery(title, ids, more ? undefined : id, chrono)}
          >
            <Thumb a={a} />
            {more && (
              <span>
                +{(ids.length - limit + 1).toLocaleString()}
                <ArrowUpRight size={15} />
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
