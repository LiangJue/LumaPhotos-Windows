import { useCallback, useEffect, useRef, useState } from 'react'
import { api, prettyError, type Notify } from './model'

export type Point = {
  id: string
  lat: number
  lon: number
  via: 'photo' | 'movie' | 'demo'
  time: string | null
  city: number | null
  place: string
  district?: string
  areaId?: number | null
  country: string
}
export type Stop = {
  label: string
  ids: string[]
  lat: number
  lon: number
  districts?: string[]
  nearby?: string
  returnTo?: number
  reason?: 'connection' | 'moving' | 'brief' | 'manual'
}
export type Trip = {
  id: string
  name: string
  ids: string[]
  auto: boolean
  start: string
  end: string
  stops: Stop[]
  route: Stop[]
  undatedStops: Stop[]
  passages: Stop[]
  unavailable: number
  undated: number
}
type Work = {
  active?: boolean
  phase?: 'reading' | 'paused' | 'done' | 'error' | 'waiting' | 'grouping'
  mode?: 'remaining' | 'retry'
  done?: number
  total?: number
  found?: number
  saved?: number
  errorCount?: number
  stopping?: boolean
  reason?: string
}
export type HomeCity = {
  id: number
  name: string
  country: string
  days?: number
  months?: number
  weeks?: number
}
export type TravelPrefs = {
  mode: 'auto' | 'manual'
  radius: number
  sensitivity: 'nearby' | 'balanced' | 'overnight'
  homes: HomeCity[]
  candidates: HomeCity[]
  inferred: HomeCity | null
  ignored: number
}
type Increment = { work: Work; cursor: number; points: Point[]; errors: string[]; missing: string[] }
export type LocationData = {
  points: Point[]
  missing: string[]
  errors: string[]
  checked: number
  total: number
  trips: Trip[]
  complete: boolean
  cursor: number
  enabled: boolean
  preferences: TravelPrefs
  demo: boolean
  work: Work
  revision: number
  changed?: string
}
export type Command = {
  op:
    | 'rename'
    | 'create'
    | 'add'
    | 'remove'
    | 'split'
    | 'merge'
    | 'reset'
    | 'hide'
    | 'preferences'
    | 'classify'
  transit?: string[]
  cities?: number[]
  mode?: TravelPrefs['mode']
  radius?: number
  sensitivity?: TravelPrefs['sensitivity']
  restore?: boolean
  id?: string
  name?: string
  ids?: string[]
  at?: string
  second?: string
  other?: string
}
export type Camera = { lat: number; lon: number; zoom: number }
export type Lens = {
  center?: Camera
  selected?: string[]
  city?: number
  allCities?: boolean
  year?: string
  query?: string
  scroll?: number
  page?: number
  daily?: boolean
  compact?: boolean
  station?: string
  tools?: boolean
  transit?: boolean
  moved?: boolean
}
export type TravelMemory = {
  atlas: Lens
  itinerary: Lens
  tripKey?: string
  trips: Lens
}
const blankMemory = (): TravelMemory => ({ atlas: {}, itinerary: {}, trips: {} })

function append(prev: LocationData, next: Increment): LocationData {
  // Retried rows already have an entry in errors. Other rows are new since
  // the SQLite cursor, so only the appended ids need to be indexed here.
  const touched = new Set([...next.points.map((p) => p.id), ...next.missing, ...next.errors])
  const errors = prev.errors.filter((id) => !touched.has(id)).concat(next.errors)
  const points = prev.points.concat(next.points)
  const missing = prev.missing.concat(next.missing)
  return {
    ...prev,
    points,
    missing,
    errors,
    complete: false,
    checked: points.length + missing.length + errors.length,
    cursor: next.cursor,
  }
}

// The map camera and searches only live for the current open library. They never
// become part of browse_positions or any other persisted navigation history.
export function usePlaces(g: number, visible: boolean, notify: Notify) {
  const [data, set] = useState<LocationData>()
  const [work, setWork] = useState<Work>({})
  const [busy, working] = useState(false)
  const [error, fail] = useState('')
  const memory = useRef<TravelMemory>(blankMemory())
  const seq = useRef(0)
  const pending = useRef(false)
  const mounted = useRef(true)
  const requested = useRef(false)
  const cursor = useRef(0)
  const needVisit = useRef(true)
  const refresh = useCallback(
    async (force = false, enter = false) => {
      if (!force && !requested.current) return
      requested.current = true
      const request = ++seq.current
      try {
        const result = enter
          ? await api<LocationData>('places', { op: 'enter', g })
          : await api<LocationData>('places?g=' + g)
        if (request !== seq.current || !mounted.current) return
        cursor.current = result.cursor
        needVisit.current = !result.complete && !result.work.active && result.enabled
        set(result)
        setWork(result.work)
        fail('')
      } catch (e) {
        if (request === seq.current && mounted.current) fail(prettyError(e))
      }
    },
    [g]
  )
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      seq.current++
    }
  }, [])
  useEffect(() => {
    if (visible && needVisit.current && !pending.current) void refresh(true, true)
  }, [visible, refresh])
  useEffect(() => {
    if (!work.active) return
    let disposed = false
    let timer: number
    async function poll() {
      if (!pending.current) {
        try {
          const current = seq.current
          const delta = visible
            ? await api<Increment>('places/changes?g=' + g + '&after=' + cursor.current)
            : null
          const state = delta?.work ?? (await api<Work>('places/work?g=' + g))
          if (disposed) return
          if (current === seq.current) {
            if (!state.active) {
              setWork({ ...state, active: true, phase: 'grouping' })
              await refresh()
              return
            }
            setWork(state)
            if (delta && delta.cursor > cursor.current) {
              cursor.current = delta.cursor
              set((prev) => (prev ? append(prev, delta) : prev))
            }
            fail('')
          }
        } catch (e) {
          if (!disposed) fail(prettyError(e))
        }
      }
      if (!disposed) timer = window.setTimeout(poll, visible ? 900 : 1600)
    }
    timer = window.setTimeout(poll, work.stopping ? 70 : 260)
    return () => {
      disposed = true
      window.clearTimeout(timer)
    }
  }, [g, work.active, work.stopping, refresh, visible])

  async function run(op: 'remaining' | 'retry' | 'resume' | 'pause' | 'clear', includeTrips = false) {
    if (pending.current) return false
    pending.current = true
    working(true)
    ++seq.current
    try {
      const state = await api<Work>('places', { op, g, confirm: op === 'clear', includeTrips })
      if (!mounted.current) return false
      if (op === 'clear') {
        memory.current = blankMemory()
        set(undefined)
      }
      setWork(state)
      fail('')
      if (!state.active || op !== 'pause') await refresh()
      return true
    } catch (e) {
      notify(prettyError(e))
      await refresh()
      return false
    } finally {
      pending.current = false
      working(false)
    }
  }
  async function apply(command: Command) {
    if (!data || pending.current) return
    pending.current = true
    working(true)
    ++seq.current
    try {
      const result = await api<LocationData>('journeys', { ...command, g, revision: data.revision })
      if (!mounted.current) return
      cursor.current = result.cursor
      set(result)
      setWork(result.work)
      fail('')
      return result
    } catch (e) {
      notify(prettyError(e))
      await refresh()
    } finally {
      pending.current = false
      working(false)
    }
  }
  return { data, work, busy, error, refresh, run, apply, memory }
}
export type PlaceStore = ReturnType<typeof usePlaces>
