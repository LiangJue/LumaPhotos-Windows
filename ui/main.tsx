import { useState, useRef, useEffect, useCallback } from 'react'
import { createRoot } from 'react-dom/client'
import { FileCheck, X } from 'lucide-react'
import { api, type Item, type Job, type Status, prettyError } from './model'
import { Empty } from './library'
import { FileDrop } from './drop'
import { Scanning } from './scanning'
import { Spinner } from './common'
import './theme.css'
import { Gallery } from './gallery'

function ExportProgress() {
  const [job, update] = useState<Job>({})
  useEffect(() => {
    const start = (ev: Event) => update((ev as CustomEvent).detail)
    window.addEventListener('luma-job', start)
    return () => window.removeEventListener('luma-job', start)
  }, [])
  useEffect(() => {
    if (!job.active) return
    let closed = false
    const id = window.setInterval(async () => {
      try {
        const current = (await api<Status>('state')).export
        if (closed) return
        if (!current.active && document.querySelector('.export-panel')) update({})
        else update(current)
      } catch {
        if (!closed) update({ error: '请检查导出目录' })
      }
    }, 650)
    return () => {
      closed = true
      clearInterval(id)
    }
  }, [job.active, job.id])
  if (!job.active && !job.folder && !job.error) return null
  return (
    <div className="task-chip" role="status">
      {job.active ? (
        <>
          <Spinner />
          <span>{job.label}…</span>
        </>
      ) : (
        <>
          <FileCheck size={17} />
          <span>{job.error || '副本已导出'}</span>
          {job.folder && (
            <button className="text-button" onClick={() => api('reveal', { export: true })}>
              打开目录
            </button>
          )}
          <button aria-label="关闭导出提示" onClick={() => update({})}>
            <X size={16} />
          </button>
        </>
      )}
    </div>
  )
}
function App() {
  const [s, set] = useState<Status | null>(null),
    [items, setItems] = useState<Item[]>([])
  const [message, show] = useState(''),
    timer = useRef(0)
  const [fatal, fail] = useState('')
  const [busy, mark] = useState(false)
  const [issues, tellOffline] = useState<Record<string, string>>({})
  useEffect(() => {
    tellOffline({})
    if (s?.phase !== 'ready' || s.demo) return
    let running = false,
      quit = false
    async function probe() {
      if (running || quit) return
      running = true
      try {
        const data = await api('connected')
        if (!quit) tellOffline(data.issues || {})
      } catch {
      } finally {
        running = false
      }
    }
    const t = setInterval(probe, 12000)
    window.addEventListener('focus', probe)
    return () => {
      quit = true
      clearInterval(t)
      window.removeEventListener('focus', probe)
    }
  }, [s?.generation, s?.phase])
  const loaded = useRef(-1)
  const latest = useRef(-1)
  const viewing = useRef({ generation: -1, id: '' })
  const launched = useRef(-1)
  const [dismissed, dismiss] = useState(-1)
  const inProgress = useRef(false)
  const pendingEdits = useRef(new Map<string, Item>())
  const toast = useCallback((msg: string) => {
    clearTimeout(timer.current)
    show(msg)
    timer.current = window.setTimeout(() => show(''), 3000)
  }, [])
  const take = useCallback(async (status: Status) => {
    if (status.generation < latest.current) return
    if (status.generation !== latest.current) {
      pendingEdits.current.clear()
      clearTimeout(timer.current)
      show('')
    }
    latest.current = status.generation
    if (status.launch && launched.current !== status.generation) {
      launched.current = status.generation
      setItems([status.launch])
    }
    if (status.phase === 'ready' && status.generation !== loaded.current) {
      const data = await api<Item[]>('items?g=' + status.generation)
      if (status.generation !== latest.current) return
      loaded.current = status.generation
      const edits = pendingEdits.current
      setItems(edits.size ? data.map((a) => edits.get(a.id) ?? a) : data)
      edits.clear()
      if (status.skipped) toast('有 ' + status.skipped + ' 个文件或目录无法读取')
    }
    set(status)
  }, [])
  useEffect(() => {
    api<Status>('state')
      .then(take)
      .catch((e) => fail(prettyError(e)))
  }, [])
  useEffect(() => {
    if (!s || ['ready', 'idle', 'error'].includes(s.phase)) return
    let canceled = false
    const id = window.setTimeout(async () => {
      try {
        const state = await api<Status>('state')
        if (!canceled) await take(state)
      } catch (e) {
        if (!canceled && s.generation === latest.current) fail(prettyError(e))
      }
    }, 210)
    return () => {
      canceled = true
      clearTimeout(id)
    }
  }, [s])
  async function folder(op: string, id?: string) {
    if (inProgress.current) return
    inProgress.current = true
    mark(true)
    try {
      const next = await api<Status>('folder', { op, id, g: s?.generation })
      await take(next)
    } catch (e) {
      toast(prettyError(e))
    } finally {
      inProgress.current = false
      mark(false)
    }
  }
  useEffect(() => {
    if (!s || !['idle', 'ready'].includes(s.phase)) return
    const h = (e: KeyboardEvent) => {
      if (
        e.defaultPrevented ||
        e.isComposing ||
        document.querySelector('.viewer.editing,.duo,.scrim,.selection-bar')
      )
        return
      if (e.ctrlKey && e.key.toLowerCase() === 'o' && (e.shiftKey || s.phase === 'idle')) {
        e.preventDefault()
        folder(e.shiftKey ? 'file' : 'pick')
      }
    }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  })
  const update = async (a: Item, data: Partial<Item>) => {
    try {
      const g = latest.current
      const changed = await api<Item>('edit/' + a.id, data)
      if (latest.current !== g) return changed
      if (loaded.current !== g) pendingEdits.current.set(changed.id, changed)
      const replace = (all: Item[]) => all.map((old) => (old.id === changed.id ? changed : old))
      setItems(replace)
      return changed
    } catch (e) {
      toast(prettyError(e))
      throw e
    }
  }
  if (fatal)
    return (
      <main className="scanning">
        <h2>图库暂时无法连接</h2>
        <p>{fatal}</p>
        <button className="primary" onClick={() => location.reload()}>
          重新连接
        </button>
      </main>
    )
  return (
    <>
      <FileDrop
        notify={toast}
        blocked={busy || !s || !['idle', 'ready'].includes(s.phase)}
        open={(token) => folder('native', token)}
      />
      {!s ? (
        <div className="scanning">
          <Spinner />
        </div>
      ) : s.phase === 'idle' ? (
        <Empty status={s} folder={folder} />
      ) : s.phase !== 'ready' && !(s.launch && dismissed !== s.generation && !s.error) ? (
        <Scanning
          key={s.generation}
          s={s}
          cancel={() => folder('cancel')}
          notify={toast}
          view={(id) => {
            viewing.current = { generation: s.generation, id }
          }}
        />
      ) : (
        <Gallery
          key={s.generation + '/' + (s.focusId || '')}
          status={s}
          items={items}
          firstPhoto={viewing.current.generation === s.generation ? viewing.current.id : s.focusId || ''}
          leaveQuickView={() => {
            viewing.current = { generation: s.generation, id: '' }
            dismiss(s.generation)
          }}
          folder={folder}
          notify={toast}
          issues={issues}
          update={update}
          reload={async () => {
            const [all, latest] = await Promise.all([
              api<Item[]>('items?g=' + s.generation),
              api<Status>('state'),
            ])
            if (latest.generation === s.generation) {
              setItems(all)
              set(latest)
            }
          }}
          replaceItems={(changed) => {
            const byId = new Map(changed.map((a) => [a.id, a]))
            setItems((all) => all.map((a) => byId.get(a.id) ?? a))
          }}
        />
      )}
      <ExportProgress />
      {message && (
        <div className="toast" role="status">
          {message}
        </div>
      )}
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
