import { useCallback, useEffect, useRef } from 'react'
import { api, type Status } from './model'
import { filterKeys, page, type Source, type Filter, type View } from './browse'

const rememberable: Source[] = [...filterKeys, 'root', 'album', 'folder', 'day']
export function previous(status: Status): View {
  const p = status.spot
  const initial = page(status.practice ? 'collections' : 'all')
  if (!p || !rememberable.includes(p.source as Source)) return initial
  if (p.source === 'root' && !status.sources?.some((s) => s.id === p.value && s.online)) return initial
  const view = page(p.source as Source, p.value)
  if (filterKeys.includes(p.filter as Filter)) view.filter = p.filter as Filter
  view.age = p.age || 'all'
  if (p.date) view.date = p.date
  if (p.period) view.period = p.period
  if (p.maybe && (view.source === 'screens' || view.filter === 'screens')) view.maybe = true
  view.ascending = p.ascending
  return view
}

export function usePosition(
  s: Status,
  v: View,
  anchor: string,
  offset: number,
  columns: number,
  shotColumns: number,
  live: boolean
) {
  // Save the item under the top row. Restoring a pixel offset alone would drift
  // every time a newer shoot was added, or the window width changed.
  const pending = useRef<object | null>(null)
  const writing = useRef(Promise.resolve())
  const flush = useCallback(() => {
    const value = pending.current
    if (value) {
      pending.current = null
      writing.current = writing.current.then(async () => {
        try {
          await api('position', value)
        } catch {
          /* A folder switch can invalidate an in-flight position. */
        }
      })
    }
    return writing.current
  }, [])
  useEffect(() => {
    if (
      !live ||
      !anchor ||
      s.demo ||
      v.search !== null ||
      v.shelf !== 'all' ||
      !rememberable.includes(v.source)
    )
      return
    pending.current = {
      g: s.generation,
      spot: {
        anchor,
        offset,
        source: v.source,
        filter: v.filter,
        age: v.age,
        date: v.date,
        period: v.period,
        maybe: v.maybe,
        value: v.source === 'root' || v.source === 'album' ? v.value : undefined,
        ascending: v.ascending,
        columns,
        shotColumns,
      },
    }
    const id = setTimeout(flush, 300)
    return () => clearTimeout(id)
  }, [s.generation, s.demo, anchor, offset, columns, shotColumns, v, live, flush])
  return flush
}
