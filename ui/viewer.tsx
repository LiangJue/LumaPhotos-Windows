import { useEffect, useRef, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Download,
  Heart,
  Info as InfoIcon,
  SlidersHorizontal,
  Play,
  Pause,
  Volume2,
  VolumeX,
  Undo2,
  Redo2,
  Repeat,
  ArrowLeftRight,
  Eye,
  Fullscreen,
  Images,
  AlertTriangle,
  FolderPlus,
  Check,
  ScanLine,
} from 'lucide-react'
import {
  api,
  blank,
  coverIndex,
  clamp,
  displayDate,
  media,
  playbackInfo,
  shot,
  issueName,
  stamp,
  warn,
  type Item,
  type PlaybackInfo,
  type Recipe,
  type Update,
  type Notify,
} from './model'
import { Icon, Thumb, Live, Spinner, Modal, Row } from './common'
import { Adjust, CropControls, Styles, ToolBar, type Tool, type Change } from './controls'
import { Timeline } from './timeline'
import { Stage } from './stage'
import { InfoCard, ExportPanel } from './sheets'
type Props = {
  item: Item
  items: Item[]
  back: () => void
  navigate: (a: Item) => void
  update: Update
  notify: Notify
  selection?: { selected: boolean; toggle: () => void }
  shots?: boolean
  origin?: string
  addAlbum?: () => void
  preview?: boolean
  playOnce?: boolean
  showcase?: boolean
  reading?: boolean
}
type PlayMode = 'live' | 'loop' | 'bounce' | 'long' | 'off'
const effectText = {
  live: '实况',
  loop: '循环播放',
  bounce: '来回播放',
  long: '长曝光',
  off: '关闭实况',
}
type Sheet = '' | 'info' | 'export' | 'effects' | 'cancel' | 'restore'
export function Viewer({
  item: a,
  items,
  back,
  navigate,
  update,
  notify,
  selection,
  shots,
  origin,
  addAlbum,
  preview,
  playOnce,
  showcase,
  reading,
}: Props) {
  const [playback, setPlayback] = useState<PlaybackInfo | null>(null),
    [loadError, setLoadError] = useState('')
  const cachedOnly = playback !== null && 'cachedOnly' in playback
  const info = cachedOnly ? null : playback
  const [sheet, setSheet] = useState<Sheet>(''),
    [bars, setBars] = useState(true)
  const [editing, setEditing] = useState(false),
    [tool, setTool] = useState<Tool>(a.kind === 'live' ? 'live' : 'adjust')
  const [r, setR] = useState<Recipe>(a.edit || blank),
    [frame, setFrame] = useState(0)
  const [showOriginal, original] = useState(r.key === null),
    [onVideo, videoOn] = useState(false)
  const [canPlay, loaded] = useState(false),
    [noVideo, failed] = useState(false),
    [playing, playState] = useState(false)
  const [silent, silence] = useState(!!playOnce),
    [mode, effect] = useState<PlayMode>('live')
  const [compare, comparing] = useState(false),
    [saving, busy] = useState(false)
  const [movieTime, setTime] = useState(0)
  const [loadedPoster, setLoadedPoster] = useState('')
  const [past, setPast] = useState<Recipe[]>([]),
    [future, setFuture] = useState<Recipe[]>([])
  const vref = useRef<HTMLVideoElement>(null),
    tick = useRef(0),
    intent = useRef(0),
    lastChange = useRef(0)
  const firstPlay = useRef(!!playOnce)
  const current = items.findIndex((t) => t.id === a.id)
  const base = a.edit || blank
  const live = a.kind === 'live',
    video = a.kind === 'video'
  const canEdit =
    !preview &&
    !!info &&
    !video &&
    !(a.livp && a.status === 'error') &&
    (!live || (!noVideo && !!info.frames.length && info.frames.length <= 1200))
  const times = playback?.frames || [],
    end = r.end ?? times.length - 1
  const t0 = times[r.start] || 0,
    t1 = times[end + 1] ?? playback?.duration ?? a.seconds
  const aspect = info?.w && info.h ? (r.turn % 2 ? info.h / info.w : info.w / info.h) : 1
  const equal = (left: Recipe, right: Recipe) =>
    Object.keys(blank).every(
      (k) => JSON.stringify(left[k as keyof Recipe]) === JSON.stringify(right[k as keyof Recipe])
    )
  const dirty = !equal(r, base)
  const soundOff = !a.sound || r.muted || silent
  useEffect(() => {
    let removed = false
    playbackInfo(a)
      .then((d) => {
        if (!removed) {
          setPlayback(d)
          if (!('cachedOnly' in d)) setFrame(coverIndex(a, d, r))
        }
      })
      .catch((e) => {
        if (!removed) setLoadError(e.message)
      })
    return () => {
      removed = true
      cancelAnimationFrame(tick.current)
      intent.current++
    }
  }, [a.id])
  useEffect(() => {
    const v = vref.current
    if (v) v.muted = soundOff
  }, [soundOff, canPlay])
  function pause(returnToCover = false) {
    firstPlay.current = false
    intent.current++
    cancelAnimationFrame(tick.current)
    vref.current?.pause()
    playState(false)
    if (returnToCover && !video) {
      videoOn(false)
      original(r.key == null)
      if (info) setFrame(coverIndex(a, info, r))
    }
  }
  function seek(idx: number, orig = false) {
    pause()
    const t = times[idx]
    if (t == null) return
    setFrame(idx)
    original(orig)
    videoOn(!orig)
    const v = vref.current
    if (v && !orig)
      v.currentTime = t + Math.min(0.003, ((times[idx + 1] ?? (info?.duration || Infinity)) - t) * 0.25)
  }
  function play(fromStart = false, override?: PlayMode) {
    firstPlay.current = false
    const v = vref.current
    if (!v || !playback || noVideo) {
      notify('视频暂不可用，请检查磁盘连接和文件格式')
      return
    }
    const chosen = editing ? 'live' : override || mode
    if (chosen === 'off' && !editing) return
    const id = ++intent.current
    cancelAnimationFrame(tick.current)
    v.muted = soundOff
    if (fromStart || v.currentTime < t0 || v.currentTime >= t1 - 0.035 || (!onVideo && !video))
      v.currentTime = t0 + 0.0001
    videoOn(true)
    playState(true)
    original(false)
    const endPlay = () => {
      if (id === intent.current) pause(!editing)
    }
    let reversing = 0,
      prev = -1
    function animate() {
      if (!v || id !== intent.current) return
      const now = performance.now()
      if (reversing) {
        const t = t1 - (now - reversing) / 1000
        if (t <= t0) {
          v.currentTime = t0
          v.play().catch(endPlay)
          reversing = 0
        } else if (!v.seeking) v.currentTime = t
      } else if (v.currentTime >= t1 - 0.012 || v.ended) {
        if (chosen === 'loop' || chosen === 'bounce') {
          if (chosen === 'bounce') {
            v.pause()
            reversing = now
          } else {
            v.currentTime = t0
            v.play().catch(endPlay)
          }
        } else {
          if (video) v.currentTime = 0
          if (editing && times.length) setFrame(end)
          endPlay()
          return
        }
      }
      if (editing || video) {
        const t = v.currentTime
        if (video) setTime(t)
        if (times.length) {
          let lo = 0,
            hi = times.length
          while (lo < hi) {
            const m = (lo + hi) >> 1
            if (times[m] <= t + 0.001) lo = m + 1
            else hi = m
          }
          const idx = clamp(lo - 1, r.start, end)
          if (prev !== idx) {
            setFrame(idx)
            prev = idx
          }
        }
      }
      tick.current = requestAnimationFrame(animate)
    }
    v.play()
      .then(() => {
        if (id === intent.current) tick.current = requestAnimationFrame(animate)
      })
      .catch((err) => {
        if (id === intent.current) {
          pause(true)
          if (err.name !== 'AbortError') notify('这段视频暂时无法播放')
        }
      })
  }
  useEffect(() => {
    if (!firstPlay.current || !playback || !canPlay || !live || editing || sheet || playing) return
    firstPlay.current = false
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) play(true, 'live')
  }, [playback, canPlay, live, editing, sheet, playing])
  function toggle() {
    if (playing) pause(!editing)
    else {
      if (mode === 'off' || mode === 'long') effect('live')
      play(false, mode === 'off' || mode === 'long' ? 'live' : mode)
    }
  }
  function hold(down: boolean) {
    if (mode === 'off' || mode === 'long' || !live) return
    if (down) play(true, 'live')
    else pause(true)
  }
  function step(dir: number) {
    const n = items[current + dir]
    if (n && !editing) {
      pause()
      navigate(n)
    }
  }
  function panel(s: Sheet) {
    if (cachedOnly && (s === 'info' || s === 'export' || s === 'restore')) {
      notify('当前为离线预览，请接回原盘并刷新图库')
      return
    }
    pause(true)
    setBars(true)
    setSheet(s)
  }
  const change: Change = (p, merge = false) => {
    const n = { ...r, ...p }
    if (JSON.stringify(n) === JSON.stringify(r)) return
    const now = performance.now()
    if (!merge || now - lastChange.current > 340) setPast((q) => [...q.slice(-49), r])
    lastChange.current = merge ? now : 0
    setFuture([])
    setR(n)
  }
  function apply(n: Recipe) {
    pause()
    setR(n)
    original(n.key === null)
    videoOn(n.key !== null)
    if (info && live) seek(coverIndex(a, info, n), n.key === null)
  }
  function undo(reverse = false) {
    const values = reverse ? future : past
    if (!values.length) return
    if (reverse) {
      setFuture(values.slice(0, -1))
      setPast([...past, r])
    } else {
      setPast(values.slice(0, -1))
      setFuture([...future, r])
    }
    apply(values.at(-1)!)
  }
  function edit() {
    if (!canEdit) return
    pause(true)
    effect('live')
    setBars(true)
    silence(false)
    setTool(live ? 'live' : 'adjust')
    setPast([])
    setFuture([])
    setEditing(true)
    setR(base)
  }
  function cancel() {
    if (editing && dirty) {
      panel('cancel')
      return
    }
    if (editing) {
      setEditing(false)
      pause(true)
      setR(base)
      return
    }
    back()
  }
  async function commit(n: Recipe) {
    if (saving) return
    pause()
    busy(true)
    try {
      const updated = await update(a, { edit: n })
      setEditing(false)
      setSheet('')
      videoOn(false)
      setR(updated.edit || blank)
      original(updated.edit?.key == null)
      setBars(true)
      silence(false)
      if (info) setFrame(coverIndex(updated, info, updated.edit || blank))
      notify(updated.edit ? '编辑已保存在本机，可随时复原' : '已复原到原始照片')
    } catch (e) {
      notify((e as Error).message)
    } finally {
      busy(false)
    }
  }
  const favorite = () => update(a, { favorite: !a.favorite })
  const canSelect = !!info && !loadError && (video ? canPlay : loadedPoster === media(a, 'photo', r.key))
  async function correct() {
    const classification = shot(a) === 'likely' ? 'photo' : 'screenshot'
    try {
      await update(a, { classification })
      notify(classification === 'photo' ? '已从截屏分类移出，照片仍在图库中' : '已标为截屏')
    } catch {
      /* The library reports the failed update. */
    }
  }
  useEffect(() => {
    function keypress(e: KeyboardEvent) {
      if (sheet || document.querySelector('.scrim') || saving) return
      const k = e.key.toLowerCase()
      if ((e.target as Element)?.tagName === 'INPUT' && k.startsWith('arrow')) return
      if (k === 'escape') {
        if (editing) cancel()
        else if (!bars) setBars(true)
        else back()
      } else if (k === 'f11') api('fullscreen', {})
      else if (selection && !editing && (k === ' ' || k === 'delete')) {
        if (canSelect && !e.repeat) {
          if (k === ' ' || !selection.selected) selection.toggle()
          if (k === 'delete') step(1)
        }
      } else if (k === ' ' && !e.ctrlKey && a.kind !== 'photo') toggle()
      else if (editing) {
        if (e.ctrlKey && k === 's') commit(r)
        else if (e.ctrlKey && k === 'z') undo(e.shiftKey)
        else if (e.ctrlKey && k === 'y') undo(true)
        else if (k === 'k' && live && !showOriginal) {
          pause()
          change({ key: frame })
        } else if (live && (k === 'arrowleft' || k === 'arrowright'))
          seek(clamp(frame + (k === 'arrowleft' ? -1 : 1), r.start, end))
        else return
      } else if (k === 'arrowleft' || k === 'arrowright') step(k === 'arrowleft' ? -1 : 1)
      else if (preview) return
      else if (k === 'f' && !e.ctrlKey) favorite()
      else if (k === 'i') panel('info')
      else if (k === 'e') edit()
      else if (k === 's' && e.ctrlKey) panel('export')
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', keypress)
    return () => window.removeEventListener('keydown', keypress)
  })
  const windowStart = Math.max(0, Math.min(current - 10, items.length - 21))

  return (
    <div
      className={'viewer' + (editing ? ' editing' : '') + (bars ? '' : ' immersive')}
      role="region"
      aria-label={a.name}
    >
      {editing ? (
        <header className="editor-header">
          <button className="text-button cancel" onClick={cancel}>
            取消
          </button>
          <div className="undo">
            <Icon title="撤销  Ctrl+Z" disabled={!past.length} onClick={() => undo()}>
              <Undo2 />
            </Icon>
            <Icon title="重做  Ctrl+Y" disabled={!future.length} onClick={() => undo(true)}>
              <Redo2 />
            </Icon>
          </div>
          <div className="edit-center">
            {live && (
              <Icon
                title={playing ? '暂停' : '播放实况'}
                className={playing ? 'gold' : ''}
                onClick={toggle}
              >
                <Live size={24} />
              </Icon>
            )}
            <button
              title="按住对比原始照片"
              className={'compare' + (compare ? ' gold' : '')}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId)
                pause()
                comparing(true)
              }}
              onLostPointerCapture={() => comparing(false)}
              onPointerUp={() => comparing(false)}
            >
              <Eye size={16} />
              {compare ? '原片' : '按住对比'}
            </button>
          </div>
          <button
            className="text-button reset"
            disabled={equal(r, blank)}
            onClick={() => {
              change(blank)
              apply(blank)
            }}
          >
            还原
          </button>
          <button className="done" disabled={saving} onClick={() => commit(r)}>
            {saving ? '保存中' : '完成'}
          </button>
        </header>
      ) : (
        <header className="viewer-top">
          <div className="actions">
            <Icon title={'返回' + (origin || '图库') + '  Esc'} className="round" onClick={back}>
              <ChevronLeft size={25} />
            </Icon>
            {showcase && (
              <button className="demo-return" onClick={back}>
                浏览全部样张
              </button>
            )}
            {reading && (
              <span className="quick-progress" role="status">
                <Spinner /> 正在读取同一文件夹
              </span>
            )}
            {cachedOnly && (
              <span
                className="quick-progress cached-preview"
                role="status"
                title="接回原盘并刷新图库后可编辑和导出"
              >
                离线预览
              </span>
            )}
            {shots && a.kind === 'photo' && (
              <button
                className="mini quick-classify"
                disabled={!info}
                onClick={correct}
                title={a.classification ? '手动标记' : a.why}
              >
                <ScanLine size={16} />
                {shot(a) === 'likely' ? '这不是截屏' : '标为截屏'}
              </button>
            )}
          </div>
          <div className="photo-title">
            <b>{displayDate(a)}</b>
            <small>
              {a.dateFrom !== '目录月份' && a.date.slice(11, 16)}
              {a.dateFrom &&
                a.dateFrom !== '拍摄时间' &&
                (a.dateFrom === '目录月份' ? a.dateFrom : ' · ' + a.dateFrom)}
            </small>
          </div>
          <div className="actions">
            {!preview && !cachedOnly && a.edit && (
              <button onClick={() => panel('restore')} className="text-button red">
                复原
              </button>
            )}
            {addAlbum && (
              <Icon
                title="加入相簿"
                className="round viewer-add"
                onClick={() => {
                  pause(true)
                  addAlbum()
                }}
              >
                <FolderPlus size={19} />
              </Icon>
            )}
            <Icon title="全屏  F11" className="round" onClick={() => api('fullscreen', {})}>
              <Fullscreen size={19} />
            </Icon>
            {!preview && (
              <button
                title="信息  I"
                aria-label="信息  I"
                className="round info-action"
                onClick={() => panel('info')}
                disabled={!info}
              >
                <InfoIcon size={19} />
                <span>信息与评分</span>
              </button>
            )}
          </div>
        </header>
      )}
      <Stage
        longExposure={!editing && mode === 'long'}
        item={a}
        info={info}
        r={compare ? blank : r}
        posterKey={compare ? null : r.key}
        onPosterLoad={selection ? setLoadedPoster : undefined}
        videoRef={vref}
        videoOn={!compare && onVideo}
        videoReady={canPlay}
        videoError={noVideo}
        onReady={() => loaded(true)}
        onError={() => failed(true)}
        onEnded={() => {
          if (video) setTime(0)
        }}
        hold={hold}
        change={change}
        cropping={editing && tool === 'crop' && !compare}
        editing={editing}
        onClick={() => {
          if (video) toggle()
          else setBars((t) => !t)
        }}
        onStep={step}
      >
        {!editing && bars && (
          <>
            {live && (
              <div className={'effect-live glass ' + (playing ? 'playing' : '')}>
                <button
                  onClick={toggle}
                  title={mode === 'off' || mode === 'long' ? '返回实况播放' : '播放实况  空格'}
                >
                  <Live size={18} />
                  {effectText[mode]}
                </button>
                <Icon title="实况播放方式" onClick={() => panel('effects')}>
                  <ChevronDown size={14} />
                </Icon>
              </div>
            )}
            {live && mode !== 'long' && mode !== 'off' && a.sound && !r.muted && (
              <Icon
                title={silent ? '开启声音' : '静音预览'}
                className="stage-mute glass"
                onClick={() => silence(!silent)}
              >
                {silent ? <VolumeX size={17} /> : <Volume2 size={17} />}
              </Icon>
            )}
            {current > 0 && (
              <Icon title="上一张" onClick={() => step(-1)} className="stage-arrow left">
                <ChevronLeft />
              </Icon>
            )}
            {current < items.length - 1 && (
              <Icon title="下一张" onClick={() => step(1)} className="stage-arrow right">
                <ChevronRight />
              </Icon>
            )}
            {warn(a) && !noVideo && !preview && (
              <button className="pair-warning" onClick={() => info && panel('info')}>
                <AlertTriangle size={16} />
                {issueName(a)}　查看信息
              </button>
            )}
            {video && canPlay && !playing && (
              <Icon title="播放视频" onClick={toggle} className="big-play glass">
                <Play fill="white" />
              </Icon>
            )}
          </>
        )}
        {loadError || noVideo || (a.kind === 'video' && a.seconds > 600) ? (
          <div className="video-err">
            {loadError ||
              (a.seconds > 600 ? '长视频请在资源管理器中打开' : '无法播放此短片，请检查文件')}
          </div>
        ) : null}
      </Stage>
      {editing ? (
        <div className="edit-bottom">
          <div className="tool-specific">
            {tool === 'live' &&
              info &&
              (canPlay ? (
                <Timeline
                  notify={notify}
                  a={a}
                  info={info}
                  r={r}
                  frame={frame}
                  seek={seek}
                  change={change}
                  playing={playing}
                  toggle={toggle}
                  showOriginal={showOriginal}
                />
              ) : noVideo ? (
                <p>无法播放这段实况</p>
              ) : (
                <Spinner label="正在读取实况" />
              ))}
            {tool === 'adjust' && <Adjust r={r} change={change} />}
            {tool === 'styles' && <Styles r={r} change={change} a={a} />}
            {tool === 'crop' && <CropControls r={r} aspect={aspect} change={change} />}
          </div>
          <ToolBar
            tool={tool}
            setTool={(s) => {
              pause(true)
              setTool(s)
            }}
            live={live}
            r={r}
          />
        </div>
      ) : (
        <footer className="viewer-bottom">
          {video && canPlay && (
            <div className="movie-controls">
              <Icon title={playing ? '暂停' : '播放'} onClick={toggle}>
                {playing ? <Pause /> : <Play />}
              </Icon>
              {stamp(movieTime)}
              <input
                type="range"
                aria-label="视频进度"
                min="0"
                max={a.seconds}
                step=".01"
                value={movieTime}
                onChange={(e) => {
                  if (vref.current) {
                    vref.current.currentTime = +e.target.value
                    setTime(+e.target.value)
                  }
                }}
              />
              {stamp(a.seconds)}
              <Icon title={silent ? '打开声音' : '静音'} onClick={() => silence(!silent)}>
                {silent ? <VolumeX /> : <Volume2 />}
              </Icon>
            </div>
          )}
          <div className="strip">
            {items.slice(windowStart, windowStart + 21).map((x) => (
              <button
                className={x.id === a.id ? 'focus' : ''}
                key={x.id}
                aria-label={'查看 ' + x.name}
                onClick={() => navigate(x)}
              >
                <Thumb a={x} />
              </button>
            ))}
          </div>
          <div className="footer-actions">
            {preview ? (
              <div className="index-readonly">
                {reading ? '正在核对实况配对 · 确认后可编辑' : '只读预览 · 图库核对完成后可编辑和选片'}
              </div>
            ) : (
              <>
                <Icon
                  title="导出副本  Ctrl+S"
                  className="round export"
                  disabled={cachedOnly}
                  onClick={() => panel('export')}
                >
                  <Download size={21} />
                </Icon>
                <div className="footer-middle glass">
                  <Icon title={a.favorite ? '取消收藏' : '收藏  F'} onClick={favorite}>
                    <Heart
                      fill={a.favorite ? '#ff4261' : 'none'}
                      color={a.favorite ? '#ff4261' : 'currentColor'}
                    />
                  </Icon>
                  {live && (
                    <Icon
                      title={playing ? '暂停' : '播放实况'}
                      className={playing ? 'gold' : ''}
                      onClick={toggle}
                    >
                      <Live size={24} />
                    </Icon>
                  )}
                  <Icon title="编辑  E" disabled={!canEdit} onClick={edit}>
                    <SlidersHorizontal />
                  </Icon>
                </div>
                {selection ? (
                  <button
                    className={'mini select-photo' + (selection.selected ? ' is-selected' : '')}
                    disabled={!canSelect}
                    aria-pressed={selection.selected}
                    onClick={selection.toggle}
                    title="空格勾选，Delete 勾选并看下一张"
                  >
                    {selection.selected && <Check size={16} />}
                    {selection.selected ? '已选中' : '选择'}
                  </button>
                ) : (
                  <button
                    className="edit-btn"
                    disabled={!canEdit}
                    onClick={edit}
                    style={video ? { display: 'none' } : undefined}
                  >
                    编辑
                  </button>
                )}
              </>
            )}
          </div>
        </footer>
      )}
      {sheet === 'info' && info && (
        <InfoCard item={a} detail={info} close={() => setSheet('')} update={update} notify={notify} />
      )}
      {sheet === 'export' && (
        <ExportPanel
          longExposure={mode === 'long'}
          item={a}
          close={() => setSheet('')}
          update={update}
          notify={notify}
        />
      )}
      {sheet === 'effects' && (
        <Modal caption="实况播放方式" close={() => setSheet('')}>
          <div className="pref-block">
            {(['live', 'loop', 'bounce', 'long', 'off'] as PlayMode[]).map((s, i) => (
              <Row
                key={s}
                label={effectText[s]}
                icon={[<Live />, <Repeat />, <ArrowLeftRight />, <Eye />, <Images />][i]}
                checked={s === mode}
                onClick={() => {
                  setSheet('')
                  effect(s)
                  pause(true)
                  if (s === 'loop' || s === 'bounce') play(true, s)
                }}
              />
            ))}
          </div>
          <p className="fine">循环和来回仅用于预览。长曝光会叠加选段内的画面，可另存为 JPEG。</p>
        </Modal>
      )}
      {sheet === 'cancel' && (
        <Modal caption="放弃这次编辑？" close={() => setSheet('')}>
          <p>尚未点按“完成”的改动会丢失，原片和上一次编辑会保留。</p>
          <button
            className="secondary wide red"
            onClick={() => {
              apply(base)
              setEditing(false)
              setSheet('')
              videoOn(false)
            }}
          >
            放弃更改
          </button>
          <button className="secondary wide" onClick={() => setSheet('')}>
            继续编辑
          </button>
        </Modal>
      )}
      {sheet === 'restore' && (
        <Modal caption="复原到原片？" close={() => setSheet('')}>
          <p>移除本机保存的编辑记录，保留已导出的副本。</p>
          <button className="secondary wide red" onClick={() => commit(blank)}>
            复原
          </button>
          <button className="secondary wide" onClick={() => setSheet('')}>
            取消
          </button>
        </Modal>
      )}
    </div>
  )
}
