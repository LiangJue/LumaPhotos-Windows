import { useMemo, useState } from 'react'
import {
  Album,
  Check,
  Combine,
  Pencil,
  Plus,
  RotateCcw,
  Scissors,
  Minus,
  Search,
  EyeOff,
  Signpost,
} from 'lucide-react'
import type { AlbumStore } from '../albums'
import { captureDay, matchesQuery, termsOf } from '../browse'
import { usePage } from '../cleanModel'
import { Modal, Thumb } from '../common'
import type { Notify } from '../model'
import type { LocationData, PlaceStore, Trip, Command } from '../places'
import { type Photos, period } from './shared'

const labels = {
  create: '新建旅程',
  rename: '修改旅程名称',
  split: '拆分旅程',
  merge: '合并旅程',
  album: '存为相簿',
  add: '补入照片',
  remove: '从旅程移除',
  reset: '取消手动整理',
  hide: '忽略这次建议',
}
export type Task = keyof typeof labels | 'classify'
type Edit = (op: Task) => void
export function TripActions({
  trip,
  edit,
  blocked,
  canMerge,
}: {
  trip: Trip
  edit: Edit
  blocked: boolean
  canMerge: boolean
}) {
  const unavailable = !!trip.unavailable
  return (
    <div className="trip-tools">
      <button className="mini trip-rename" disabled={blocked} onClick={() => edit('rename')}>
        <Pencil size={14} />
        改名
      </button>
      <button
        className="mini trip-album"
        disabled={blocked || unavailable}
        onClick={() => edit('album')}
      >
        <Album size={14} />
        存为相簿
      </button>
      <button className="mini trip-add" disabled={blocked} onClick={() => edit('add')}>
        <Plus size={15} />
        补入照片
      </button>
      <button
        className="mini trip-split"
        disabled={blocked || trip.ids.length < 2 || unavailable}
        onClick={() => edit('split')}
      >
        <Scissors size={14} />
        拆分
      </button>
      <button
        className="mini trip-merge"
        disabled={blocked || unavailable || !canMerge}
        onClick={() => edit('merge')}
      >
        <Combine size={14} />
        合并
      </button>
      <button
        className="mini trip-remove"
        disabled={blocked || trip.ids.length < 2}
        onClick={() => edit('remove')}
      >
        <Minus size={14} />
        移除照片
      </button>
      {trip.stops.length + trip.passages.length > 0 && (
        <button
          className="mini trip-classify"
          disabled={blocked || unavailable}
          onClick={() => edit('classify')}
        >
          <Signpost size={14} />
          调整停留点
        </button>
      )}
      {trip.auto && (
        <button className="mini trip-hide" disabled={blocked} onClick={() => edit('hide')}>
          <EyeOff size={14} />
          这不是旅行
        </button>
      )}
      {!trip.auto && (
        <button className="mini trip-reset" disabled={blocked} onClick={() => edit('reset')}>
          <RotateCcw size={14} />
          取消手动整理
        </button>
      )}
      {blocked && <p className="geo-note">请先暂停位置读取，再调整旅程。</p>}
    </div>
  )
}
type Props = {
  task: keyof typeof labels
  photos: Photos
  trip?: Trip
  geo: PlaceStore
  data: LocationData
  albums: AlbumStore
  close: () => void
  change: (id: string) => void
  notify: Notify
}
export function TripEditor({ task, photos, trip, geo, data, albums, close, change, notify }: Props) {
  const [name, setName] = useState(trip?.name || '')
  const [second, nextName] = useState(trip ? trip.name + '（下）' : '')
  const [other, merge] = useState('')
  const [at, split] = useState('')
  const [query, search] = useState('')
  const [onlyMissing, filter] = useState(false)
  const [includeTransit, include] = useState(true)
  const moving = trip?.passages.reduce((n, s) => n + s.ids.length, 0) || 0
  const [selected, pick] = useState<Set<string>>(() => new Set())
  function clearSelection() {
    pick(new Set())
    split('')
    merge('')
  }
  const picking = ['create', 'add', 'remove', 'split'].includes(task)
  const adding = task === 'create' || task === 'add'
  const naming = !['add', 'remove', 'reset', 'hide'].includes(task)
  const members = useMemo(() => new Set(trip?.ids), [trip])
  const missing = useMemo(() => new Set(data.missing), [data])
  const options = useMemo(() => {
    const terms = termsOf(query)
    if (task === 'merge') {
      return data.trips.filter(
        (t) =>
          t.id !== trip?.id &&
          !t.unavailable &&
          terms.every((k) => (t.name + ' ' + period(t)).toLowerCase().includes(k))
      )
    }
    return []
  }, [task, data.trips, query, trip])
  const list = useMemo(() => {
    if (!picking) return []
    const keys = adding ? [...photos.keys()] : trip?.ids || []
    const terms = termsOf(query)
    return keys
      .map((id, i) => ({ id, i }))
      .filter(({ id, i }) => {
        if (task === 'split' && !i) return false
        if (adding && members.has(id)) return false
        if (onlyMissing && !missing.has(id)) return false
        const a = photos.get(id)
        return !!a && matchesQuery(a, terms)
      })
  }, [photos, query, onlyMissing, missing, adding, members, task, trip, picking])
  const { first, pager } = usePage(
    query + String(onlyMissing),
    task === 'merge' ? options.length : list.length,
    task === 'merge' ? 7 : 12
  )
  function select(id: string) {
    if (task === 'split') {
      split(id)
      return
    }
    const ids = new Set(selected)
    if (ids.has(id)) ids.delete(id)
    else if (ids.size >= 6000) {
      notify('每次最多选择 6,000 项')
      return
    } else ids.add(id)
    pick(ids)
  }
  const removingAll = task === 'remove' && selected.size >= members.size
  const busy = geo.busy || albums.busy
  const invalid =
    busy ||
    !!geo.work.active ||
    (naming && !name.trim()) ||
    (task === 'split' && (!at || !second.trim())) ||
    (task === 'merge' && !other) ||
    (picking && task !== 'split' && (!selected.size || removingAll)) ||
    (task === 'album' && (!albums.ready || !!albums.error))
  async function save() {
    if (invalid) return
    if (task === 'album' && trip) {
      if (
        await albums.apply({
          op: 'create',
          kind: 'album',
          name,
          trip: trip.id,
          tripRevision: data.revision,
          includeTransit,
        })
      ) {
        close()
        notify('已按旅程顺序存入「' + name.trim() + '」')
      }
      return
    }
    if (task === 'album') return
    const command: Command = { op: task, name, id: trip?.id, other, at, second, ids: [...selected] }
    const result = await geo.apply(command)
    if (result) {
      change(result.changed || '')
      notify(
        task === 'hide'
          ? '已忽略本次建议，可在旅程设置中恢复'
          : task === 'reset'
            ? '已取消手动整理，原片和相簿均保留'
            : task === 'split'
              ? '已拆分成两段旅程'
              : task === 'merge'
                ? '已按拍摄时间合并'
                : '旅程已保存到本机'
      )
    }
  }
  const index = at && trip ? trip.ids.indexOf(at) : 0
  const otherTrip = other && data.trips.find((t) => t.id === other)
  return (
    <Modal
      className={'geo-dialog trip-editor' + (picking ? ' wide' : '')}
      caption={labels[task]}
      close={() => {
        if (!busy) close()
      }}
    >
      {task === 'hide' ? (
        <p>
          不再显示「{trip?.name}」这组照片的自动建议。照片在地图和图库中都能找到。你可在旅程设置里恢复。
        </p>
      ) : task === 'reset' ? (
        <p>
          将移除「{trip?.name}
          」的名称和成员关系，照片可重新参与自动建议。没有定位或可靠拍摄时间的照片可能不再出现在建议中。原片和已保存的相簿都会保留。
        </p>
      ) : task === 'album' ? (
        <p>
          把 {((trip?.ids.length || 0) - (includeTransit ? 0 : moving)).toLocaleString()}{' '}
          项按旅程顺序保存为独立相簿。以后调整旅程不会影响这本相簿。
        </p>
      ) : task === 'merge' ? (
        <p>选择另一段旅程。合并后会按拍摄时间重新排序，重复的照片只保留一次。</p>
      ) : task === 'split' ? (
        <p>选择第二段的第一张照片。两段都将保存为手动旅程。</p>
      ) : task === 'remove' ? (
        <p>只移除旅程中的引用。照片仍在图库里，之后可以再次参与自动建议。</p>
      ) : adding ? (
        <p>可补入没有定位的照片。没有可靠拍摄日期的项目排在最后，未定位的项目不会标上地图。</p>
      ) : (
        <p>保存后，这段旅程的名称和照片成员将保留在本机。</p>
      )}
      {task === 'album' && !!moving && (
        <label className="geo-check">
          <input type="checkbox" checked={includeTransit} onChange={(e) => include(e.target.checked)} />
          包含途中拍摄的 {moving.toLocaleString()} 项
        </label>
      )}
      {naming && (
        <div className="geo-fields">
          <label>
            {task === 'split' ? '第一段' : task === 'album' ? '相簿名' : '旅程名'}
            <input
              maxLength={80}
              value={name}
              placeholder="输入名称"
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing) void save()
              }}
            />
          </label>
          {task === 'split' && (
            <label>
              第二段
              <input maxLength={80} value={second} onChange={(e) => nextName(e.target.value)} />
            </label>
          )}
        </div>
      )}
      {(picking || task === 'merge') && (
        <div className="geo-pick-top">
          <div className="geo-search">
            <Search size={16} />
            <input
              aria-label="筛选候选项"
              placeholder={picking ? '搜索日期、文件名或文件夹' : '搜索旅程名称或日期'}
              value={query}
              onChange={(e) => {
                clearSelection()
                search(e.target.value)
              }}
            />
          </div>
          {adding && (
            <label className="geo-check">
              <input
                type="checkbox"
                checked={onlyMissing}
                onChange={(e) => {
                  clearSelection()
                  filter(e.target.checked)
                }}
              />
              仅看已确认无位置
            </label>
          )}
          {pager}
        </div>
      )}
      {task === 'merge' && (
        <div className="geo-merge-list">
          {options.slice(first, first + 7).map((t) => (
            <button
              key={t.id}
              onClick={() => merge(t.id)}
              className="place-result"
              aria-pressed={other === t.id}
            >
              <span className="geo-print">
                <Thumb a={photos.get(t.ids[0])!} />
              </span>
              <span>
                {t.name}
                <small>
                  {period(t)} · {t.ids.length.toLocaleString()} 项
                </small>
              </span>
              {other === t.id && <Check size={16} />}
            </button>
          ))}
          {!options.length && <p>没有符合条件的完整旅程</p>}
        </div>
      )}
      {picking && (
        <div className="geo-picker">
          {list.slice(first, first + 12).map(({ id, i }) => {
            const a = photos.get(id)!
            const checked = task === 'split' ? at === id : selected.has(id)
            return (
              <button
                className="geo-print"
                aria-pressed={checked}
                title={a.name}
                key={id}
                onClick={() => select(id)}
              >
                <Thumb a={a} />
                {checked && (
                  <i>
                    <Check size={16} />
                  </i>
                )}
                <small>
                  {task === 'split' ? i + 1 + ' · ' : ''}
                  {captureDay(a) ? a.date.slice(2, 16).replace('T', ' ') : '日期未知'}
                </small>
              </button>
            )
          })}
          {!list.length && (
            <p>
              {onlyMissing
                ? '没有已确认无位置的候选照片，可先读取位置或取消筛选。'
                : '没有符合条件的照片'}
            </p>
          )}
        </div>
      )}
      {task === 'album' && albums.error && <p>{albums.error}</p>}
      <div className="geo-dialog-actions">
        <span>
          {task === 'split' && trip
            ? at
              ? '第一段 ' + index + ' 项 · 第二段 ' + (trip.ids.length - index) + ' 项'
              : '选择分界照片'
            : picking
              ? removingAll
                ? '请至少保留一项'
                : '已选 ' + selected.size.toLocaleString() + ' 项'
              : otherTrip
                ? '已选「' + otherTrip.name + '」'
                : ''}
        </span>
        <button className="secondary" disabled={busy} onClick={close}>
          取消
        </button>
        <button className="primary trip-save" disabled={invalid} onClick={save}>
          {
            {
              album: '存为相簿',
              reset: '确认取消整理',
              hide: '忽略这次建议',
              merge: '合并',
              split: '拆分',
              remove: '移除引用',
              create: '创建',
              add: '加入旅程',
              rename: '保存',
            }[task]
          }
        </button>
      </div>
    </Modal>
  )
}
