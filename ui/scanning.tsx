import { useEffect, useRef, useState } from 'react'
import { Pause, Play, TriangleAlert, Images } from 'lucide-react'
import { api, clamp, prettyError, type Item, type Status, type Notify } from './model'
import { Spinner } from './common'
import { Wall, useSelection } from './wall'
import { Viewer } from './viewer'
import './progress.css'

// The number of files isn't known during enumeration. Sample actual reads
// only, and discard a speed estimate across pauses or an index reuse burst.
function useRemaining(s: Status) {
  const [label, setLabel] = useState('')
  const sample = useRef<{ start: number; count: number } | null>(null)
  useEffect(() => {
    if (s.paused || s.phase !== 'reading' || !s.total || s.count >= s.total) {
      sample.current = null
      setLabel('')
      return
    }
    const now = performance.now()
    const reads = s.count - (s.reused || 0)
    const previous = sample.current
    if (!previous || reads < previous.count) {
      sample.current = { start: now, count: reads }
      setLabel('')
      return
    }
    const seconds = (now - previous.start) / 1000
    const work = reads - previous.count
    if (seconds < 6 || work < 24) return
    const left = ((s.total - s.count) * seconds) / work
    setLabel(
      left > 90
        ? '还需约 ' + Math.ceil(left / 60) + ' 分钟'
        : left >= 8
          ? '还需约 ' + Math.ceil(left / 5) * 5 + ' 秒'
          : '即将完成读取'
    )
    if (seconds > 30) sample.current = { start: now - 12000, count: reads - (work * 12) / seconds }
  }, [s.phase, s.count, s.total, s.reused, s.paused])
  return label
}

export function Scanning({
  s,
  cancel,
  notify,
  view,
}: {
  s: Status
  cancel: () => void
  notify: Notify
  view: (id: string) => void
}) {
  const [items, setItems] = useState<Item[]>([])
  const [key, show] = useState('')
  const [focus, remember] = useState('')
  const [changing, setBusy] = useState(false)
  const pending = useRef(false)
  const opened = useRef(performance.now())
  const seconds = Math.floor((performance.now() - opened.current) / 1000)
  const [width, resize] = useState(window.innerWidth)
  const selection = useSelection(items, true)
  const total = s.previewCount || 0
  const remaining = useRemaining(s)
  useEffect(() => {
    function size() {
      resize(window.innerWidth)
    }
    window.addEventListener('resize', size)
    return () => window.removeEventListener('resize', size)
  }, [])
  useEffect(() => {
    if (pending.current || items.length >= total || s.error) return
    pending.current = true
    api<Item[]>('previews?g=' + s.generation + '&first=' + items.length)
      .then((chunk) => {
        if (chunk.length) setItems((list) => list.concat(chunk))
      })
      .catch((e) => notify(prettyError(e)))
      .finally(() => {
        pending.current = false
      })
  }, [s, items.length])
  const current = key ? items.find((a) => a.id === key) : null
  const stage = s.paused
    ? '已暂停'
    : s.phase === 'walking'
      ? '正在查找文件'
      : s.phase === 'reading'
        ? '正在读取拍摄信息'
        : s.phase === 'pairing'
          ? '正在核对实况配对'
          : '无法读取图库'
  const context = s.label + ((s.sources?.length || 0) > 1 && s.scanning ? ' · ' + s.scanning : '')
  const count =
    (s.phase === 'walking' ? '' : s.count.toLocaleString() + ' / ') +
    s.total.toLocaleString() +
    ' 个文件'
  async function toggle() {
    setBusy(true)
    try {
      await api('scan', { g: s.generation, paused: !s.paused })
    } catch (e) {
      notify(prettyError(e))
    } finally {
      setBusy(false)
    }
  }
  function open(item: Item) {
    remember('')
    show(item.id)
    view(item.id)
  }
  const controls = (
    <div className="buttons">
      {!s.error && s.phase !== 'pairing' && (
        <button className="secondary index-toggle" onClick={toggle} disabled={changing}>
          {s.paused ? <Play size={16} /> : <Pause size={16} />}
          {s.paused ? '继续读取' : '暂停'}
        </button>
      )}
      <button className="text-button index-cancel" onClick={cancel}>
        {s.error ? '返回' : '取消'}
      </button>
    </div>
  )
  if (!items.length || s.error)
    return (
      <main className="scanning">
        {s.error ? <TriangleAlert size={42} color="#ffbd45" /> : s.paused ? <Pause /> : <Spinner />}
        <h2>{stage}</h2>
        <p>{s.error || context}</p>
        {s.phase === 'reading' && <progress value={s.count} max={s.total || 1} />}
        {!s.error && (
          <span>
            {count}
            {!!s.reused && '　·　复用 ' + s.reused.toLocaleString() + ' 份索引'}
            {remaining && '　·　' + remaining}
          </span>
        )}
        {controls}
      </main>
    )
  return (
    <>
      <main className={'gallery index-browser' + (current ? ' covered' : '')} inert={!!current}>
        <header className="index-head">
          <div className="index-title">
            <h1>图库</h1>
            <small>{context}</small>
          </div>
          <div className="index-meter">
            <div>
              <strong>{stage}</strong>
              <span>{count}</span>
            </div>
            <progress value={s.phase === 'walking' ? undefined : s.count} max={s.total || 1} />
          </div>
          {controls}
        </header>
        <div className="index-status">
          <Images size={16} />
          已可预览 {items.length.toLocaleString()} 项
          <span>照片与实况短片配对后算 1 项。现在可预览，核对完成后可选片和编辑。</span>
          {seconds >= 10 && (
            <small>
              {remaining || '已用 ' + Math.floor(seconds / 60) + ' 分 ' + (seconds % 60) + ' 秒'}
            </small>
          )}
        </div>
        <Wall
          items={items}
          open={open}
          cols={clamp(Math.round(width / 208), 4, 10)}
          shots={false}
          choice={selection}
          focus={focus}
          onDate={() => {}}
          initial={0}
          saveTop={() => {}}
          preview
        />
      </main>
      {current && (
        <Viewer
          key={current.id}
          item={current}
          items={items}
          navigate={open}
          preview
          back={() => {
            remember(current.id)
            show('')
            view('')
          }}
          origin="预览"
          notify={notify}
          update={async (a) => a}
        />
      )}
    </>
  )
}
