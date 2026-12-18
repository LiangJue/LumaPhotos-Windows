import * as L from 'leaflet'
import { api } from '../model'
import type { Point } from '../places'

// Public vector data only. A z0 tile spans a 512 CSS-pixel world at Leaflet
// zoom 1. Above zoom 8 crop the finest regional tile instead of inventing roads.
const SIZE = 512
const EXTENT = 16384
type Tile = [number, number[][]][]
type City = [number, number, string, number, number, string, number, string]
type Country = [number, number, string, number]
type Hierarchy = {
  cities: Record<number, [string, string, string]>
  parents: Record<number, [number, string]>
}
export type Names = { cities: City[]; countries: Country[]; hierarchy: Hierarchy }
export type Areas = Record<string, Country[]>
let details: Promise<Areas> | undefined
export function regionalNames() {
  if (!details)
    details = api<Areas>('atlas/areas').catch((e) => {
      details = undefined
      throw e
    })
  return details
}
let names: Promise<Names> | undefined
export function gazetteer() {
  if (!names)
    names = Promise.all([
      api<Omit<Names, 'hierarchy'>>('atlas/labels'),
      api<Hierarchy>('atlas/localities'),
    ])
      .then(([base, hierarchy]) => ({ ...base, hierarchy }))
      .catch((e) => {
        names = undefined
        throw e
      })
  return names
}
const tiles = new Map<string, Promise<Tile>>()
function tileData(path: string) {
  let value = tiles.get(path)
  if (value) tiles.delete(path)
  else
    value = api<Tile>(path).catch((e) => {
      tiles.delete(path)
      throw e
    })
  tiles.set(path, value)
  if (tiles.size > 72) tiles.delete(tiles.keys().next().value!)
  return value
}

const water = '#122e48'
const palette = ['#274544', '#3c5051', water, '#26618a', '#638782', '#92aaa2', '#6c7876', '#ac9670']
function paint(canvas: HTMLCanvasElement, data: Tile, z: number, parts: number, ox: number, oy: number) {
  const ctx = canvas.getContext('2d', { alpha: false })!
  const ratio = canvas.width / SIZE
  ctx.scale(ratio, ratio)
  ctx.fillStyle = water
  ctx.fillRect(0, 0, SIZE, SIZE)
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'
  const scale = (parts * SIZE) / EXTENT
  const thickness = [
    0,
    0,
    0,
    Math.min(2, z * 0.16),
    0.75,
    1.1,
    Math.min(2, z * 0.12),
    Math.min(3.4, z * 0.2),
  ]
  let previous = -1
  for (const [kind, paths] of data) {
    if (kind !== previous) {
      ctx.strokeStyle = ctx.fillStyle = palette[kind]
      ctx.lineWidth = thickness[kind] || 1
      ctx.setLineDash(kind === 4 ? [3, 3] : kind === 5 ? [6, 3] : [])
      ctx.globalAlpha = kind === 4 || kind === 6 ? 0.65 : kind === 7 ? 0.82 : 1
      previous = kind
    }
    ctx.beginPath()
    for (const path of paths) {
      ctx.moveTo(path[0] * scale - ox, path[1] * scale - oy)
      for (let j = 2; j < path.length; j += 2) ctx.lineTo(path[j] * scale - ox, path[j + 1] * scale - oy)
      if (kind < 3) ctx.closePath()
    }
    if (kind < 3) ctx.fill('evenodd')
    else ctx.stroke()
  }
  if (z > 9) {
    // A subtle metric reference texture when zoomed past the atlas detail.
    ctx.fillStyle = '#ffffff18'
    for (let x = 0; x < SIZE; x += 32) for (let y = 0; y < SIZE; y += 32) ctx.fillRect(x, y, 1.5, 1.5)
  }
}

export class OfflineLayer extends L.GridLayer {
  constructor() {
    super({ tileSize: SIZE, minZoom: 1, maxZoom: 18, updateWhenIdle: true, keepBuffer: 1 })
  }
  protected createTile({ x, y, z }: L.Coords, done: L.DoneCallback) {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = Math.round(SIZE * Math.min(2, window.devicePixelRatio))
    const level = Math.min(7, z - 1)
    const parts = 2 ** (z - 1 - level)
    tileData(['atlas', level, Math.floor(x / parts), Math.floor(y / parts)].join('/'))
      .then((data) => {
        if (canvas.isConnected) paint(canvas, data, z, parts, (x % parts) * SIZE, (y % parts) * SIZE)
        done(undefined, canvas)
      })
      .catch((e) => done(e, canvas))
    return canvas
  }
}

export const projectLat = (lat: number) => Math.max(-85.05112878, Math.min(85.05112878, lat))
// Find the complement of the widest EMPTY longitude interval. This keeps
// shots either side of the date line near each other even in a multi-year trip.
export function bounds(points: Point[]) {
  let south = 90,
    north = -90
  const lons = points
    .map((p) => {
      north = Math.max(north, projectLat(p.lat))
      south = Math.min(south, projectLat(p.lat))
      return p.lon
    })
    .sort((a, b) => a - b)
  let west = lons[0],
    east = lons[lons.length - 1],
    gap = west + 360 - east
  for (let i = 1; i < lons.length; i++) {
    if (lons[i] - lons[i - 1] > gap) {
      gap = lons[i] - lons[i - 1]
      west = lons[i]
      east = lons[i - 1] + 360
    }
  }
  return L.latLngBounds([south, west], [north, east])
}
export function fit(map: L.Map, points: Point[], max = 10) {
  if (points.length) {
    map.fitBounds(bounds(points), {
      paddingTopLeft: [69, 88],
      paddingBottomRight: [69, 62],
      maxZoom: max,
      animate: false,
    })
  } else {
    const z = Math.min(4, Math.max(1, Math.round(Math.log2(map.getSize().x / 256))))
    map.setView([27, 100], z, { animate: false })
  }
}

type Box = { x: number; y: number; w: number; h: number }
export type Pin = { x: number; y: number; points: Point[]; shift: number; caption?: string }
export type Annotation = {
  x: number
  y: number
  text: string
  country: boolean
  major: boolean
  water?: boolean
}
const seas: Country[] = [
  [32, -173, '北 太 平 洋', 2],
  [-25, -135, '南 太 平 洋', 2],
  [34, -39, '北 大 西 洋', 2],
  [-28, -18, '南 大 西 洋', 2],
  [-24, 79, '印 度 洋', 2],
  [40, 132, '日 本 海', 5],
  [34, 123, '黄 海', 6],
  [16, 114, '南 海', 5],
  [55, -85, '哈 得 孙 湾', 5],
]
export function layout(
  map: L.Map,
  points: Point[],
  names: Names | undefined,
  areas?: Areas,
  captions?: Map<string, string>
) {
  const z = map.getZoom(),
    size = map.getSize(),
    frame = map.getBounds()
  const center = map.getCenter().lng
  const south = frame.getSouth(),
    north = frame.getNorth(),
    west = frame.getWest(),
    east = frame.getEast()
  const onScreen: string[] = []
  const radius = 88
  const grid = new Map<string, Pin>()
  const pins: Pin[] = []
  const boxes: Box[] = [
    { x: size.x - 35, y: 72, w: 28, h: 66 },
    { x: size.x - 134, y: size.y - 13, w: 134, h: 18 },
  ]
  const project = (lat: number, lon: number) => {
    lat = projectLat(lat)
    if (lat < south || lat > north) return
    const lng = lon + 360 * Math.round((center - lon) / 360)
    if (lng < west || lng > east) return
    return map.latLngToContainerPoint([lat, lng])
  }
  for (const p of points) {
    const pos = project(p.lat, p.lon)
    if (!pos) continue
    onScreen.push(p.id)
    const { x, y } = pos
    const a = Math.floor(x / radius),
      b = Math.floor(y / radius)
    let found: Pin | undefined
    for (let i = a - 1; !found && i <= a + 1; i++)
      for (let j = b - 1; j <= b + 1; j++) {
        const head = grid.get(i + ',' + j)
        if (head && Math.abs(head.x - x) < radius && Math.abs(head.y - y) < radius) {
          found = head
          break
        }
      }
    if (found) found.points.push(p)
    else {
      const flip = y < 86
      const cx = Math.max(43, Math.min(x, size.x - 43))
      const pin = { x, y, points: [p], shift: cx - x }
      grid.set(a + ',' + b, pin)
      pins.push(pin)
      boxes.push({ x: cx, y: y + (flip ? 38 : -38), w: 44, h: 44 })
    }
  }
  const annotations: Annotation[] = []
  const limit = Math.min(125, Math.ceil((size.x * size.y) / (z <= 3 ? 22000 : 12800)))
  const named = new Set<string>()
  for (const p of pins) {
    const cities = [...new Set(p.points.map((o) => o.place).filter(Boolean))]
    if (!cities.length) continue
    const fine = captions?.get(p.points[0].id)
    const shared = fine && p.points.every((o) => captions?.get(o.id) === fine)
    const label =
      cities.length > 1 ? cities[0] + '等 ' + cities.length + ' 地' : shared ? fine : cities[0]
    const x = p.x + p.shift,
      y = p.y + (p.y < 86 ? -22 : 22)
    const w = Math.min(82, label.length * 7 + 10)
    if (named.has(label) || x < w || x > size.x - w || y < 14 || y > size.y - 17) continue
    if (boxes.some((b) => Math.abs(b.x - x) < b.w + w + 3 && Math.abs(b.y - y) < b.h + 9)) continue
    p.caption = label
    boxes.push({ x, y, w, h: 12 })
    named.add(label)
    if (cities.length === 1 && !shared) named.add(cities[0])
  }
  function label(entry: City | Country, country = false, water = false) {
    const [lat, lon, text, scale] = entry
    const pos = project(lat, lon)
    if (!pos || !text || text.length > 32 || named.has(text) || annotations.length >= limit) return
    const major = country || scale < z - 1 || (entry[6] || 0) > 1500000
    const w = (text.length + text.replace(/[\x00-\x7f]/g, '').length) * (major ? 4.2 : 3.3) + 6
    const x = pos.x,
      y = pos.y
    if (x < w || x > size.x - w || y < 13 || y > size.y - 18) return
    if (boxes.some((b) => Math.abs(b.x - x) < b.w + w + 10 && Math.abs(b.y - y) < b.h + 14)) return
    annotations.push({ x, y, text, country, major, water })
    named.add(text)
    boxes.push({ x, y, w, h: 12 })
  }
  if (names) {
    if (z <= 7) for (const sea of seas) if (sea[3] <= z) label(sea, true, true)
    if (z <= 6) for (const c of names.countries) if (c[3] <= Math.max(2, z - 1)) label(c, true)
    for (const c of names.cities) {
      if (c[3] > z || annotations.length >= limit) break
      const rel = names.hierarchy.parents[c[4]]
      const area = rel ? names.hierarchy.cities[rel[0]] : undefined
      if (area && rel[0] !== c[4]) {
        if (z < 10 || !rel[1]) continue
        label([c[0], c[1], rel[1].split(' · ').at(-1)!, c[3]])
      } else if (area && c[2] !== area[0]) label([c[0], c[1], area[0], c[3]])
      else label(c)
    }
    if (z >= 9 && areas) {
      // Dense area labels are consulted only for the current one-degree cells.
      for (let lat = Math.floor(south); lat <= Math.floor(north); lat++) {
        for (let lng = Math.floor(west); lng <= Math.floor(east); lng++) {
          const lon = lng - 360 * Math.floor((lng + 180) / 360)
          const bucket = areas[lat + ',' + lon]
          if (!bucket) continue
          for (const c of bucket) {
            if (c[3] > z || annotations.length >= limit) break
            label(c)
          }
        }
      }
    }
  }
  return { pins, annotations, onScreen, z }
}
