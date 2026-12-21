import React, { useState, useEffect, lazy, Suspense } from 'react'
import {
  FolderOpen,
  Settings2,
  Check,
  FileImage,
  Files,
  Images,
  MapPin,
  Download,
  Clock,
  Star,
  Video,
  Camera,
  FileCheck,
  AlertCircle,
  ScanLine,
} from 'lucide-react'
import {
  api,
  displayDate,
  shot,
  media,
  issueName,
  warn,
  sizeText,
  type Item,
  type Info,
  type Job,
  type Notify,
  type Update,
} from './model'
import { Live, Icon, Modal, Row, Spinner } from './common'

const PhotoMap = lazy(() => import('./geo/PhotoMap'))

export function InfoCard({
  item,
  detail,
  close,
  update,
  notify,
}: {
  item: Item
  detail: Info
  close: () => void
  update: Update
  notify: Notify
}) {
  const [note, setNote] = useState(item.note || '')
  const [map, showMap] = useState(false)
  const [saving, setSaving] = useState(false)
  async function classify(classification: Item['classification']) {
    if (saving) return
    setSaving(true)
    try {
      await update(item, { classification, note })
      notify(
        classification === 'photo' ? '已标为普通照片' : classification ? '已标为截屏' : '已恢复自动分类'
      )
      close()
    } catch {
      /* The library reports the error. */
    } finally {
      setSaving(false)
    }
  }
  async function commit() {
    if (item.note === note || (!item.note && !note)) return
    setSaving(true)
    try {
      await update(item, { note })
      notify('说明已存到本机')
    } finally {
      setSaving(false)
    }
  }
  if (map && detail.location)
    return (
      <Suspense
        fallback={
          <div className="scrim">
            <Spinner label="正在读取离线底图" />
          </div>
        }
      >
        <PhotoMap item={item} location={detail.location} close={() => showMap(false)} />
      </Suspense>
    )
  return (
    <Modal
      close={() => {
        if (note !== item.note) commit()
        close()
      }}
      caption="信息"
      className="info-modal"
    >
      <div className="info-head">
        <img src={media(item)} alt="" />
        <div>
          <strong>{item.name}</strong>
          <div className="starbar">
            {Array.from({ length: 5 }, (_, i) => (
              <Icon
                key={i}
                title={i + 1 + ' 星'}
                onClick={() => update(item, { stars: item.stars === i + 1 ? 0 : i + 1 })}
              >
                <Star
                  size={17}
                  color={(item.stars || 0) > i ? '#ffd45a' : '#929298'}
                  fill={(item.stars || 0) > i ? '#ffd45a' : 'none'}
                />
              </Icon>
            ))}
          </div>
        </div>
      </div>
      <div className="note-box">
        <input
          value={note}
          maxLength={400}
          onChange={(e) => setNote(e.target.value)}
          placeholder="添加说明，可在图库中搜索"
          aria-label="说明"
          onKeyDown={(e) => {
            if (e.key === 'Enter') commit()
          }}
        />
        {note !== (item.note || '') && (
          <button className="text-button" onClick={commit} disabled={saving}>
            保存
          </button>
        )}
      </div>
      <div className="pref-block facts">
        <div>
          <Clock />
          {displayDate(item)}　{item.dateFrom !== '目录月份' && item.date.slice(11, 19)}
          {item.dateFrom && item.dateFrom !== '拍摄时间' && ' · ' + item.dateFrom}
        </div>
        <div>
          <FileImage />
          {detail.w && detail.h ? detail.w + ' × ' + detail.h : '未知尺寸'}　·　{sizeText(item.size)}
        </div>
        {detail.camera && (
          <div>
            <Camera />
            {detail.camera}
          </div>
        )}
        {detail.technical && (
          <div>
            <Settings2 />
            {detail.technical}
          </div>
        )}
        {detail.gps && (
          <div>
            <MapPin />
            <span>
              {detail.location?.place && (
                <strong className="capture-city">
                  {[detail.location.place, detail.location.district].filter(Boolean).join(' · ')}
                </strong>
              )}
              {detail.gps}
              <small>
                {detail.location?.via === 'movie'
                  ? item.kind === 'live'
                    ? '来自实况短片的定位'
                    : '来自视频的定位'
                  : '来自照片的定位'}
              </small>
            </span>
            {detail.location && (
              <button className="mini photo-map-link" onClick={() => showMap(true)}>
                查看地图
              </button>
            )}
          </div>
        )}
        {!!detail.movie && (
          <div>
            <Video />
            {detail.codec}　{detail.videoW} × {detail.videoH}　{detail.duration.toFixed(2)} 秒
          </div>
        )}
      </div>
      {item.kind === 'photo' && (
        <div className="pref-block classification">
          <Row
            icon={<ScanLine />}
            disabled={saving}
            label={shot(item) === 'likely' ? '这不是截屏' : '标为截屏'}
            sub={
              item.classification
                ? '已手动标为' + (item.classification === 'screenshot' ? '截屏' : '普通照片')
                : item.why || '仅更新本机分类，保留原片'
            }
            onClick={() => classify(shot(item) === 'likely' ? 'photo' : 'screenshot')}
          />
          {shot(item) === 'maybe' && (
            <Row label="标为普通照片" disabled={saving} onClick={() => classify('photo')} />
          )}
          {item.classification && (
            <Row label="恢复自动分类" disabled={saving} onClick={() => classify(null)} />
          )}
        </div>
      )}
      {!!item.status && (
        <div className="pref-block facts">
          {item.splitSource && (
            <small>照片和短片位于两个来源，可一同浏览及加入相簿。为防止拆分，已整组保护。</small>
          )}
          <div>
            {warn(item) ? <AlertCircle className="gold" /> : <Check className="blue" />}
            {item.accepted ? '已手动确认配对' : issueName(item)}
          </div>
          {detail.movie && item.kind === 'live' && item.status !== 'package' && (
            <small>{item.livp ? '短片保存在 LIVP 原件中' : detail.movie}</small>
          )}
          {(detail.identifier || detail.videoId) && (
            <small>
              {item.status === 'package' ? (detail.identifier ? '照片标识' : '短片标识') : '配对标识'}
              {'　'}
              {detail.identifier || detail.videoId}
            </small>
          )}
          {item.status === 'name' && (
            <button className="text-button" onClick={() => update(item, { accepted: !item.accepted })}>
              {item.accepted ? '撤销确认' : '确认照片与短片属于同一组'}
            </button>
          )}
        </div>
      )}
      <div className="pref-block">
        <Row
          icon={<FolderOpen />}
          label="在资源管理器中显示"
          sub={detail.path}
          onClick={() => api('reveal', { id: item.id }).catch((e) => notify(e.message))}
        />
      </div>
    </Modal>
  )
}
type Format = 'live' | 'live-jpg' | 'photo' | 'video' | 'original' | 'long'
export function ExportPanel({
  item,
  close,
  update,
  notify,
  longExposure = false,
}: {
  item: Item
  close: () => void
  update: Update
  notify: Notify
  longExposure?: boolean
}) {
  const [mode, setMode] = useState<Format>(
    longExposure
      ? 'long'
      : !item.edit
        ? 'original'
        : item.kind === 'live'
          ? 'live'
          : item.kind === 'photo'
            ? 'photo'
            : 'original'
  )
  const [gps, setGps] = useState(true)
  const [job, setJob] = useState<Job>({})
  useEffect(() => {
    api('state').then((s) => {
      if (s.export?.active) setJob(s.export)
    })
  }, [])
  const [choose, setChoose] = useState(false)
  const requireOK = item.status === 'name' && !item.accepted && mode !== 'original'
  const options: [Format, string, string, React.ReactNode][] = [
    ['live', '实况照片', 'HEIC + MOV　·　新配对标识与封面时间', <Live size={22} />],
    ['live-jpg', '兼容格式实况照片', 'JPEG + MOV　·　适合更多看图软件', <Images />],
    ['photo', '静态照片', 'JPEG　·　导出当前封面及调整', <FileImage />],
    ['long', '模拟长曝光', 'JPEG　·　叠加选段里的画面，适合固定机位', <Clock />],
    ['video', '存储为视频', 'MP4　·　应用修剪和声音设置', <Video />],
    [
      'original',
      '未修改的原片',
      item.livp ? '完整复制 LIVP 文件，核对 SHA-256' : '附带同名 AAE，逐个核对 SHA-256',
      <Files />,
    ],
  ]
  async function save() {
    setChoose(true)
    try {
      const j = await api<Job>('export/' + item.id, { format: mode, location: gps })
      if (!j.cancelled) {
        setJob(j)
        window.dispatchEvent(new CustomEvent('luma-job', { detail: j }))
      }
    } catch (e) {
      setJob({ error: (e as Error).message })
    } finally {
      setChoose(false)
    }
  }
  useEffect(() => {
    if (!job.active) return
    const t = setInterval(async () => {
      try {
        const state = await api('state')
        if (state.export.id === job.id) setJob(state.export)
      } catch {
        setJob({ error: '无法读取任务进度，请检查导出文件夹' })
      }
    }, 400)
    return () => clearInterval(t)
  }, [job.active, job.id])
  return (
    <Modal
      caption={job.folder ? '副本已保存' : job.active ? '正在导出' : '导出副本'}
      close={close}
      className="export-panel"
    >
      {job.active ? (
        <div className="job-state">
          <Spinner />
          <h3>{job.label}</h3>
          <p>原片会保留在原处。可以关闭面板继续浏览。</p>
        </div>
      ) : job.folder ? (
        <div className="job-done">
          <FileCheck size={42} color="#47ce84" />
          <strong>{job.files?.join('  +  ')}</strong>
          <p>{job.folder}</p>
          <button
            className="primary wide"
            onClick={() => api('reveal', { export: true }).catch((e) => notify(e.message))}
          >
            <FolderOpen size={18} />
            打开导出目录
          </button>
          <button className="secondary wide" onClick={close}>
            完成
          </button>
        </div>
      ) : (
        <>
          <div className="pref-block">
            {options.map(([id, title, sub, icon]) =>
              item.kind === 'live' ||
              id === 'original' ||
              (id === 'photo' && item.kind === 'photo' && !(item.livp && item.status === 'error')) ? (
                <Row
                  key={id}
                  checked={mode === id}
                  label={title}
                  sub={sub}
                  icon={icon}
                  onClick={() => setMode(id)}
                />
              ) : null
            )}
          </div>
          {mode === 'original' && (
            <p className="fine">原片包含已有的拍摄地点等信息。不会应用本机编辑。</p>
          )}
          {mode !== 'original' && (
            <label className="switch-line">
              保留已有定位信息
              <input type="checkbox" checked={gps} onChange={(e) => setGps(e.target.checked)} />
            </label>
          )}
          {mode.startsWith('live') && (
            <p className="fine">
              会重新编码为 SDR 副本，可能不保留景深、HDR 和苹果编辑记录。回导 iPhone
              前请先用一组副本验证。
            </p>
          )}
          {requireOK && (
            <button className="box-alert" onClick={() => update(item, { accepted: true })}>
              <AlertCircle size={19} />
              仅文件名一致。已核对画面，确认配对
            </button>
          )}
          {job.error && <p className="bad">{job.error}</p>}
          <button className="primary wide" onClick={save} disabled={choose || requireOK}>
            <Download size={18} />
            {choose ? '选择中…' : '选择导出位置'}
          </button>
          <p className="fine center">每次导出都会新建文件夹，不会替换已有文件。</p>
        </>
      )}
    </Modal>
  )
}
