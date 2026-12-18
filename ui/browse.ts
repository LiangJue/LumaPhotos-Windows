import { displayDate, itemDate, shot, warn, type Item } from './model'
import type { Scope } from './cleanModel'

export const names = {
  all: '所有项目',
  live: '实况照片',
  photo: '静态照片',
  video: '视频',
  screens: '截屏',
  favorite: '个人收藏',
  edited: '已编辑',
  review: '配对异常',
  rated: '已评分',
}
export type Filter = keyof typeof names
export const filterKeys = Object.keys(names) as Filter[]
export const labels = {
  ...names,
  map: '地图',
  trips: '旅程',
  near: '相似照片',
  exact: '完全重复',
  burst: '连拍快照',
  trash: '最近删除',
}
export type Collection = Exclude<keyof typeof labels, 'all'>
export const isCollection = (key: Source): key is Collection =>
  key !== 'all' && Object.hasOwn(labels, key)
export const sectionLabels = {
  pinned: '固定',
  albums: '我的相簿',
  places: '地点与旅程',
  media: '媒体类型',
  more: '更多项目',
  days: '最近的日子',
  folders: '文件夹与来源',
}
export type Section = keyof typeof sectionLabels
export type Layout = { sections: Section[]; pinned: Collection[]; collapsed: Section[] }
export const initialLayout: Layout = {
  sections: Object.keys(sectionLabels) as Section[],
  pinned: ['live', 'screens', 'near', 'favorite', 'trash'],
  collapsed: [],
}
export const mediaTypes: Collection[] = ['video', 'live', 'screens', 'burst', 'photo']
export const moreTypes: Collection[] = [
  'near',
  'exact',
  'review',
  'trash',
  'favorite',
  'rated',
  'edited',
]
export const placeTypes: Collection[] = ['map', 'trips']
export type Source =
  | keyof typeof labels
  | 'collections'
  | 'folder'
  | 'day'
  | 'root'
  | 'album'
  | 'albumFolder'
  | 'addTo'
  | 'geoPhotos'
export type Shelf = 'year' | 'month' | 'all'
export type View = {
  source: Source
  value: string
  filter: Filter
  shelf: Shelf
  period: string
  maybe: boolean
  age: string
  date: string
  ascending: boolean
  search: null | string
  global: boolean
  mode: 'near' | 'all'
  skipped: boolean
  groupPage: number
  rootId?: string
  within?: string
  geoIds?: string[]
  tripId?: string
  tripPart?: 'all' | 'stays' | 'transit'
}
export function before(days: number) {
  const d = new Date()
  d.setHours(12, 0, 0, 0)
  d.setDate(d.getDate() - days)
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}
export function page(source: Source, value = ''): View {
  return {
    source,
    value,
    filter: 'all',
    shelf: 'all',
    period: '',
    maybe: false,
    age: 'all',
    date: before(90),
    ascending: false,
    search: null,
    global: false,
    mode: 'near',
    skipped: false,
    groupPage: 0,
  }
}
export function grouped(v: View): Scope | null {
  if (v.source === 'near') return v.mode
  return v.source === 'burst' || v.source === 'exact' ? v.source : null
}
export const isShots = (v: View) => !v.global && (v.source === 'screens' || v.filter === 'screens')
export const isRoot = (v: View) =>
  v.source === 'all' && v.filter === 'all' && !v.period && v.age === 'all'
export function heading(v: View, root: string, named?: string) {
  if (v.global) return '全部图库'
  if (v.period) return periodLabel(v.period)
  if (v.source === 'collections') return '精选集'
  if (v.source === 'geoPhotos') return v.value
  if (v.source === 'trips' && v.value) return '旅程详情'
  if (v.source === 'root') return named || '照片来源'
  if (v.source === 'albumFolder') return named || '我的相簿'
  if (v.source === 'album') return named || '相簿'
  if (v.source === 'addTo') return '添加到「' + (named || '相簿') + '」'
  if (v.source === 'folder') return v.value === '.' ? root : v.value.split(/[\\/]/).at(-1) || root
  if (v.source === 'day') return periodLabel(v.value)
  if (v.source === 'all') return v.filter === 'all' ? '图库' : names[v.filter]
  return labels[v.source]
}
export function matches(a: Item, filter: Filter, maybe = false) {
  switch (filter) {
    case 'all':
      return true
    case 'favorite':
      return !!a.favorite
    case 'edited':
      return !!a.edit
    case 'review':
      return warn(a)
    case 'rated':
      return !!a.stars
    case 'screens':
      return shot(a) === (maybe ? 'maybe' : 'likely')
    default:
      return a.kind === filter
  }
}
export function matchesQuery(a: Item, terms: string[]) {
  if (!terms.length) return true
  const text = [a.name, a.folder, a.date, itemDate(a), displayDate(a), a.note || '', names[a.kind]]
    .join(' ')
    .toLowerCase()
  return terms.every((k) => {
    // Explicit category words follow corrections even when the old name still says 截屏.
    if (['截屏', '截图', 'screenshot', 'screenshots'].includes(k)) return matches(a, 'screens')
    if (k === '待辨认') return shot(a) === 'maybe'
    if (k === '收藏' || k === '个人收藏') return !!a.favorite
    if (k === '已编辑') return !!a.edit
    if (k === '已评分') return !!a.stars
    if (k === '配对异常') return warn(a)
    if (k === '连拍' || k === '连拍快照') return !!a.burst
    return text.includes(k)
  })
}
export const termsOf = (q: string | null) => (q || '').trim().toLowerCase().split(/\s+/).filter(Boolean)
export function countTypes(items: Item[]) {
  const totals = Object.fromEntries(filterKeys.map((k) => [k, 0])) as Record<Filter, number>
  let maybe = 0
  for (const a of items) {
    for (const k of filterKeys) if (matches(a, k)) totals[k]++
    if (shot(a) === 'maybe') maybe++
  }
  return { ...totals, maybe }
}
export function baseList(items: Item[], v: View, members?: Set<string>) {
  if (v.global) return items
  const source = v.source
  if (source === 'map' || source === 'trips') return []
  if (source === 'geoPhotos') {
    const ids = new Set(v.geoIds)
    return items.filter((a) => ids.has(a.id))
  }
  if (source === 'collections' || source === 'trash' || source === 'albumFolder') return []
  if (source === 'root') return items.filter((a) => a.source === v.value)
  if (source === 'addTo')
    return items.filter((a) => (!v.rootId || a.source === v.rootId) && !members?.has(a.id))
  if (source === 'album') return items.filter((a) => members?.has(a.id))
  if (source === 'folder') return items.filter((a) => a.folder === v.value)
  if (source === 'day') return items.filter((a) => captureDay(a) === v.value)
  if (source === 'screens' || source === 'all') return items
  if (source === 'burst' || source === 'near' || source === 'exact')
    return items.filter((a) => members?.has(a.id))
  return items.filter((a) => matches(a, source))
}
export function filtered(items: Item[], v: View) {
  const terms = termsOf(v.search)
  const shots = isShots(v)
  const age = v.global ? 'all' : v.age
  const cutoff = age === 'date' ? v.date : age === 'all' ? '' : before(Number(age))
  // An incomplete custom date must not silently expand a selection to every item.
  if (age === 'date' && !cutoff) return []
  const result = items.filter((a) => {
    if (!v.global) {
      if (v.source === 'screens' && !matches(a, 'screens', v.maybe)) return false
      if (!matches(a, v.filter, v.maybe)) return false
      if (v.period && !itemDate(a).startsWith(v.period)) return false
      const date = itemDate(a)
      if (cutoff && date >= cutoff.slice(0, date.length)) return false
    }
    return matchesQuery(a, terms)
  })
  if (v.source === 'album' && !v.global) return result
  if (shots || age !== 'all') {
    result.sort((a, b) => (b.shotDate || b.date).localeCompare(a.shotDate || a.date))
  }
  return v.ascending ? result.reverse() : result
}
export function captureDay(a: Item) {
  return a.dated && a.dateFrom === '拍摄时间' ? a.date.slice(0, 10) : ''
}
export function periodLabel(k: string) {
  const [year, month, day] = k.split('-')
  return year + '年' + (month ? Number(month) + '月' : '') + (day ? Number(day) + '日' : '')
}
export function covers(items: Item[], key: (a: Item) => string) {
  const map = new Map<string, { image: Item; count: number }>()
  for (const a of items) {
    const k = key(a)
    if (!k) continue
    const row = map.get(k)
    if (row) row.count++
    else map.set(k, { image: a, count: 1 })
  }
  return [...map.entries()]
}
