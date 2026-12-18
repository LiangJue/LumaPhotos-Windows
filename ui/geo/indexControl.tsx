import { useState } from 'react'
import { ChevronRight, MapPinned, Pause, Play, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react'
import { Modal, Spinner } from '../common'
import type { PlaceStore, LocationData } from '../places'
import type { OpenPhotos } from './shared'

type IndexProps = { geo: PlaceStore; data: LocationData; gallery: OpenPhotos }
const reading = (n: number) => n.toLocaleString() + ' 项'
export function Progress({ geo }: { geo: PlaceStore }) {
  const { work, run, busy } = geo
  const n = work.done || 0
  if (!work.active && work.phase !== 'paused' && !work.reason) return null
  const grouping = work.phase === 'grouping',
    waiting = work.phase === 'waiting'
  return (
    <div className="geo-progress" role="status">
      {work.active ? <Spinner /> : <Pause size={15} />}
      <span>
        {grouping
          ? '正在整理旅程'
          : waiting
            ? '等待其他查找结束'
            : work.active
              ? '正在读取全部位置'
              : work.phase === 'error'
                ? '读取中断'
                : '位置读取已暂停'}
        　{n.toLocaleString()} / {work.total?.toLocaleString()}
      </span>
      <progress value={n} max={work.total || 1} />
      <small>
        {work.reason || (waiting ? '结束后自动继续' : '本次找到 ' + reading(work.found || 0))}
      </small>
      {work.active && !grouping ? (
        <button className="mini geo-pause" disabled={busy || work.stopping} onClick={() => run('pause')}>
          {work.stopping ? '保存进度中' : '暂停'}
        </button>
      ) : (
        work.phase === 'paused' && (
          <button className="mini geo-resume" disabled={busy} onClick={() => run('resume')}>
            <Play size={13} />
            继续读取
          </button>
        )
      )}
    </div>
  )
}
function Start({ geo, data }: { geo: PlaceStore; data: LocationData }) {
  if (data.demo || geo.work.active) return null
  return (
    <div className="geo-start">
      {data.total > data.checked && geo.work.phase !== 'paused' && (
        <button
          disabled={geo.busy}
          className="primary geo-remaining"
          onClick={() => geo.run('remaining')}
        >
          <MapPinned size={17} />
          {!data.enabled ? '开启并读取全部位置' : '继续读取全部位置'}
        </button>
      )}
      {!!data.errors.length && (
        <button disabled={geo.busy} className="secondary geo-retry" onClick={() => geo.run('retry')}>
          <RefreshCw size={16} />
          重试 {reading(data.errors.length)}
        </button>
      )}
    </div>
  )
}

export function GettingStarted({
  geo,
  data,
  trips = false,
  map,
}: {
  geo: PlaceStore
  data: LocationData
  trips?: boolean
  map?: () => void
}) {
  const paused = geo.work.phase === 'paused'
  return (
    <div className="geo-intro">
      <span className="geo-emblem">
        <MapPinned size={30} />
      </span>
      <h2>
        {!data.total
          ? '图库中还没有照片'
          : !data.enabled
            ? '已关闭位置读取'
            : paused
              ? '已保留读取进度'
              : trips
                ? '正在整理整座图库的行程'
                : '拍摄点会陆续出现在地图上'}
      </h2>
      <p>
        {trips
          ? '全部检查后，再按常住地和离开、返回的时间整理旅程。可先在地图上查看已找到的照片。'
          : '会自动检查所有照片和视频，实况照片只计一次。你可以继续看图，也可以随时暂停。'}
      </p>
      <p>
        <ShieldCheck size={16} /> 定位和地名在本机处理，原片保持不变。
      </p>
      {map && data.enabled && (
        <button className="secondary" onClick={map}>
          查看已定位的 {reading(data.points.length)}
        </button>
      )}
      <Start data={data} geo={geo} />
    </div>
  )
}

export function IndexDialog({
  geo,
  data,
  close,
  gallery,
  cleared,
}: IndexProps & { close: () => void; cleared: () => void }) {
  const [confirm, setConfirm] = useState(false)
  const [include, both] = useState(false)
  const remaining = data.total - data.checked
  const rows: [string, string[]][] = [
    ['已定位', data.points.map((p) => p.id)],
    ['没有位置', data.missing],
    ['读取失败', data.errors],
  ]
  if (confirm)
    return (
      <Modal caption="清除本机位置索引？" close={close} className="geo-dialog">
        <p>
          将清除当前资料库所有来源的定位、常住地偏好、忽略记录和自动旅程，包括未接入的硬盘。自动读取将关闭，重新开启前不会再扫描。整理练习与个人图库相互独立。
        </p>
        <p>
          默认保留你整理的旅程名称和照片引用，其中可能含有地名。已存为相簿的内容和原片里的定位始终保留。
        </p>
        <label className="geo-check">
          <input type="checkbox" checked={include} onChange={(e) => both(e.target.checked)} />
          同时删除手动整理的旅程，此操作无法撤销
        </label>
        <div className="geo-dialog-actions">
          <button className="secondary" disabled={geo.busy} onClick={() => setConfirm(false)}>
            取消
          </button>
          <button
            className="primary geo-clear-confirm"
            disabled={geo.busy}
            onClick={async () => {
              if (await geo.run('clear', include)) cleared()
            }}
          >
            {include ? '清除索引并删除旅程' : '确认清除索引'}
          </button>
        </div>
      </Modal>
    )
  return (
    <Modal caption="本机位置索引" close={close} className="geo-dialog geo-index">
      <p>
        {data.enabled
          ? '打开地图或旅程时自动检查整个图库，只读取新增和变化的项目。'
          : '自动读取已关闭。重新开启后会检查整个图库。'}
        位置保存在本机，坐标和照片不会发送给地图服务。
      </p>
      <div className="geo-totals">
        {rows.map(([name, ids]) => (
          <button
            key={name}
            className="geo-total"
            disabled={!ids.length}
            onClick={() => gallery(name, ids)}
          >
            <span>{name}</span>
            <strong>{reading(ids.length)}</strong>
            <ChevronRight size={16} />
          </button>
        ))}
        <div className="geo-total">
          <span>待读取</span>
          <strong>{reading(remaining)}</strong>
        </div>
      </div>
      <Progress geo={geo} />
      {data.errors.length > 0 && <p>连接原硬盘后可以重试。文件若有改动，请先刷新图库。</p>}
      <Start data={data} geo={geo} />
      <p className="fine">
        没有位置的照片可手动加入旅程。地图会显示已读取的结果，全部检查后才会生成自动旅程。
      </p>
      <button
        className="text-button geo-clear"
        disabled={geo.busy || geo.work.active}
        onClick={() => setConfirm(true)}
      >
        <Trash2 size={15} />
        清除位置索引…
      </button>
    </Modal>
  )
}
