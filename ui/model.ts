export const blank: Recipe = {
  turn: 0,
  flip: false,
  crop: [0, 0, 1, 1],
  style: 'original',
  muted: false,
  start: 0,
  end: null,
  key: null,
  exposure: 0,
  brightness: 0,
  highlights: 0,
  shadows: 0,
  contrast: 0,
  saturation: 0,
  warmth: 0,
  tint: 0,
}
export type Slider =
  'exposure' | 'brightness' | 'highlights' | 'shadows' | 'contrast' | 'saturation' | 'warmth' | 'tint'
export type Grade = 'original' | 'vivid' | 'amber' | 'cool' | 'cinema' | 'noir'
export type Box = [number, number, number, number]
export type Recipe = Record<Slider, number> & {
  turn: number
  flip: boolean
  crop: Box
  style: Grade
  muted: boolean
  start: number
  end: number | null
  key: number | null
}
// A source can be offline. Preserve membership order and skip unavailable items.
export function availableItems(ids: readonly string[], index: ReadonlyMap<string, Item>) {
  const result: Item[] = []
  for (const id of ids) {
    const item = index.get(id)
    if (item) result.push(item)
  }
  return result
}

export type Item = {
  id: string
  name: string
  folder: string
  source: string
  splitSource?: string
  kind: 'photo' | 'live' | 'video'
  date: string
  dated: boolean
  sound: boolean
  status: 'id' | 'package' | 'name' | 'missing' | 'ambiguous' | 'conflict' | 'error' | ''
  livp?: boolean
  livpIssue?: string
  seconds: number
  originalKey: number | null
  shot?: 'likely' | 'maybe' | ''
  classification?: 'screenshot' | 'photo' | null
  shotDate?: string
  dateFrom?: string
  why?: string
  burst?: boolean
  landscape?: boolean
  size: number
  favorite?: boolean
  accepted?: boolean
  stars?: number
  note?: string
  edit?: Recipe | null
}
export type Info = {
  frames: number[]
  w: number
  h: number
  videoW: number
  videoH: number
  technical: string
  identifier: string
  videoId: string
  movie: string | null
  gps: string
  location?: {
    latitude: number
    longitude: number
    place?: string
    district?: string
    country?: string
    city?: number | null
    via: 'photo' | 'movie'
    capturedAt: string | null
  } | null
  codec: string
  duration: number
  camera: string
  path: string
}
export type PlaybackInfo = Info | { cachedOnly: true; frames: number[]; duration: number }
export const playbackInfo = (item: Item) =>
  api<PlaybackInfo>('detail/' + item.id + (item.kind === 'live' ? '?preview=1' : ''))

export type Job = {
  id?: string
  active?: boolean
  folder?: string
  label?: string
  error?: string
  cancelled?: boolean
  files?: string[]
}
export type PhotoSource = {
  id: string
  label: string
  path: string
  online: boolean
  issue: string
  count: number
}
export type Spot = {
  anchor: string
  offset?: number
  age?: string
  date?: string
  period?: string
  maybe?: boolean
  source: string
  filter: string
  value?: string
  ascending: boolean
  columns: number
  shotColumns: number
}
export type Status = {
  phase: 'idle' | 'reading' | 'walking' | 'pairing' | 'ready' | 'error'
  notice?: string
  generation: number
  path?: string
  label?: string
  total: number
  count: number
  skipped: number
  demo: boolean
  practice?: boolean
  shallow?: boolean
  showcase?: boolean
  focusId?: string
  launch?: Item | null
  quickReadOnly?: boolean
  error?: string
  recent: { id: string; path: string; paths: string[] }[]
  recentId?: string
  sources?: PhotoSource[]
  scanning?: string
  previewCount?: number
  paused?: boolean
  reused?: number
  read?: number
  spot?: Spot | null
  export: Job
}
export type Update = (a: Item, data: Partial<Item>) => Promise<Item>
export type Notify = (message: string) => void
export const clamp = (n: number, a: number, b: number) => Math.max(a, Math.min(b, n))
export const stamp = (t: number) =>
  Math.floor(t / 60) + ':' + String(Math.floor(t % 60)).padStart(2, '0')
export const sizeText = (n: number) =>
  n === 0
    ? '0 KB'
    : n < 1048576
      ? Math.max(1, Math.round(n / 1024)) + ' KB'
      : n < 1073741824
        ? (n / 1048576).toFixed(1) + ' MB'
        : (n / 1073741824).toFixed(2) + ' GB'
export const fmtDate = (s: string, short = false) =>
  (short ? '' : s.slice(0, 4) + '年') + Number(s.slice(5, 7)) + '月' + Number(s.slice(8, 10)) + '日'
export const titleDate = (s: string) => fmtDate(s) + '  ' + s.slice(11, 16)
export const warn = (a: Item) =>
  !['id', 'package', ''].includes(a.status) && !(a.status === 'name' && a.accepted)
export function shot(a: Item) {
  if (a.kind !== 'photo' || a.classification === 'photo') return ''
  return a.classification === 'screenshot' ? 'likely' : a.shot || ''
}
export const itemDate = (a: Item) =>
  a.dateFrom === '目录月份' ? (a.shotDate || a.date).slice(0, 7) : a.date.slice(0, 10)
export const displayDate = (a: Item) =>
  a.dateFrom === '目录月份' ? itemDate(a).replace('-', '年') + '月' : fmtDate(a.date)
const issues = {
  missing: '实况配对文件缺失',
  ambiguous: '有多份可能的配对文件',
  conflict: '同名文件的配对标识冲突',
  error: '文件损坏或读取失败',
  name: '根据同名文件配对',
  id: '苹果标识已匹配',
  package: '照片和短片来自同一个 LIVP 文件',
  '': '',
}
export const issueName = (a: Item) => a.livpIssue || issues[a.status]
export const media = (a: Item, kind = 'thumb', k?: number | null) =>
  'media/' + kind + '/' + a.id + (k == null ? '' : '?f=' + k)
export const coverIndex = (item: Item, meta: Info, recipe: Recipe) => {
  if (recipe.key != null) return recipe.key
  const t = item.originalKey ?? meta.duration / 2
  return meta.frames.reduce(
    (best, f, i) => (Math.abs(t - f) < Math.abs(meta.frames[best] - t) ? i : best),
    0
  )
}
export async function api<T = any>(path: string, data?: object): Promise<T> {
  const res = await fetch(
    path,
    data
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
      : { cache: 'no-store' }
  )
  const value = await res.json()
  if (!res.ok) throw new Error(value.error || '操作失败')
  return value as T
}
export function prevNext(items: Item[], a: Item, dir: number) {
  const i = items.findIndex((x) => x.id === a.id)
  return items[i + dir]
}
export const prettyError = (err: unknown) => (err instanceof Error ? err.message : '请重新打开文件夹')
export const needColor = (r: Recipe) =>
  r.style !== 'original' ||
  r.brightness ||
  r.contrast ||
  r.saturation ||
  r.shadows ||
  r.highlights ||
  r.tint ||
  r.exposure ||
  r.warmth
export function tone(r: Recipe) {
  const [c0, v0, w0, b0] = {
    original: [0, 0, 0, 0],
    vivid: [0.22, 0.32, 0.04, 0.02],
    amber: [0.1, 0.08, 0.46, 0.04],
    cool: [0.16, 0.04, -0.44, 0.01],
    cinema: [0.32, -0.28, -0.16, -0.02],
    noir: [0.37, -2, 0, 0],
  }[r.style]
  const c = 1 + (r.contrast / 100 + c0) * 0.69,
    e = 2 ** (r.exposure * 0.0165),
    b = r.brightness * 0.0032 + b0,
    s = r.shadows * 0.0052,
    h = r.highlights * 0.0052,
    w = r.warmth / 100 + w0,
    t = r.tint / 100,
    v = Math.max(0, 1 + r.saturation / 100 + v0)
  const curves = [0.11 * w + 0.035 * t, -0.08 * t, -0.13 * w + 0.025 * t].map((temp) =>
    Array.from({ length: 33 }, (_, i) => {
      const x = i / 32
      return clamp((x * e - 0.5) * c + 0.5 + b + (1 - x) ** 2 * s + x * x * h + temp, 0, 1).toFixed(5)
    }).join(' ')
  )
  return { curves, v }
}
