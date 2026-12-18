import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { type Item, warn, issueName } from './model'
import { Icon } from './common'

export type Scope = 'near' | 'all' | 'exact' | 'burst'
export type CleanOp = 'trash' | 'restore' | 'purge'
export type Review = (op: CleanOp, ids: string[], keep?: string[]) => Promise<void>
export type Stored = {
  id: string
  size: number
  date: string
  removed: string
  kind: Item['kind']
  name: string
  folder: string
  paths: string[]
  source: string
  rootPath: string
}
export type Plan = {
  keep?: string[]
  token: string
  op: CleanOp
  items: Stored[]
  size: number
  fileCount: number
  albums: { name: string; count: number }[]
  journeys: { name: string; count: number }[]
}
export type Result = {
  op: CleanOp
  entries: string[]
  removed?: string[]
  restored?: string[]
  size: number
  failed?: string[]
  refresh?: boolean
}
export type ActionState = {
  id?: string
  active?: boolean
  done: number
  total: number
  result?: Result
  error?: string
}
export type PhotoSet = {
  id: string
  ids: string[]
  pick: string
  reason: string
  kind: 'manual' | 'similar' | 'sequence' | 'burst' | 'exact'
  similarity: number
  metrics: Record<string, { w: number; h: number; sharp: number }>
  skip?: boolean
  retained?: boolean
}
export type MatchState = {
  pausedTask?: { album: string; scope: Scope; done: number; total: number }
  taskAlbum?: string
  foreign?: boolean
  active?: boolean
  scope?: Scope
  phase?: string
  total?: number
  done?: number
  errors?: number
  cached?: number
  limit?: number
  eligible?: number
  elapsed?: number
  pauseReason?: string
  error?: string
  results?: Partial<
    Record<
      Scope,
      {
        groups: PhotoSet[]
        errors?: number
        unread?: string[]
        total?: number
        partial?: boolean
        stale?: boolean
        limited?: boolean
        checked?: number
        eligible?: number
      }
    >
  >
}
export const kindLabel = {
  manual: '手动比较',
  similar: '相似构图',
  sequence: '近拍相似',
  burst: '相机连拍',
  exact: '完全相同',
}
export function safety(a: Item): string {
  if (a.splitSource) return '跨来源实况'
  return warn(a)
    ? issueName[a.status]
    : a.favorite
      ? '已收藏'
      : a.stars
        ? '已评分'
        : a.edit
          ? '已编辑'
          : a.note?.trim()
            ? '有说明'
            : ''
}
export function toggleSet(s: Set<string>, key: string) {
  const copy = new Set(s)
  if (copy.has(key)) copy.delete(key)
  else copy.add(key)
  return copy
}
export function Pager({
  index,
  count,
  set,
}: {
  index: number
  count: number
  set: (n: number) => void
}) {
  if (count < 2) return null
  return (
    <div className="clean-pages">
      <Icon title="上一页" disabled={!index} onClick={() => set(index - 1)}>
        <ChevronLeft size={17} />
      </Icon>
      <span>
        {index + 1} / {count}
      </span>
      <Icon title="下一页" disabled={index >= count - 1} onClick={() => set(index + 1)}>
        <ChevronRight size={17} />
      </Icon>
    </div>
  )
}
export function usePage(resetKey: string, length: number, limit: number) {
  const [cur, set] = useState(0)
  const count = Math.ceil(length / limit),
    index = Math.min(cur, Math.max(0, count - 1))
  useEffect(() => set(0), [resetKey])
  return { index, count, first: index * limit, pager: <Pager index={index} count={count} set={set} /> }
}
export const protectedText =
  '收藏、有星级、有说明、已编辑或配对异常的照片会受保护，不会随其余照片一起移除。'
