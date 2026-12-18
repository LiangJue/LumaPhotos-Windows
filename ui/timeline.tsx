import { useState, useRef, type PointerEvent as Ptr } from 'react'
import { Play, Pause, Volume2, VolumeX, ChevronLeft, ChevronRight, Check, RotateCcw } from 'lucide-react'
import { media, clamp, coverIndex, type Item, type Recipe, type Info, type Notify, blank } from './model'
import { Icon, Spinner } from './common'
import type { Change } from './controls'
type Props = {
  a: Item
  info: Info
  r: Recipe
  frame: number
  seek: (i: number, orig?: boolean) => void
  change: Change
  showOriginal: boolean
  playing: boolean
  toggle: () => void
  notify: Notify
}
export function Timeline({
  a,
  info,
  r,
  frame,
  seek,
  change,
  showOriginal,
  playing,
  toggle,
  notify,
}: Props) {
  const times = info.frames,
    n = times.length
  const last = r.end ?? n - 1
  const key = coverIndex(a, info, r),
    orig = coverIndex(a, info, blank)
  const rail = useRef<HTMLDivElement>(null)
  const dragging = useRef('')
  const movedKey = useRef(false)
  const [loaded, setLoaded] = useState('loading')
  const start = r.start
  const percent = (i: number) => (i / Math.max(n, 1)) * 100 + '%'
  const endTime = times[last + 1] ?? info.duration
  const [sWidth, setWidth] = useState(700)
  const idx = (e: Ptr) =>
    clamp(
      Math.floor(
        ((e.clientX - rail.current!.getBoundingClientRect().left) / rail.current!.clientWidth) * n
      ),
      0,
      n - 1
    )
  const initiate = (e: Ptr, mode: string) => {
    e.stopPropagation()
    e.preventDefault()
    setWidth(rail.current!.clientWidth)
    e.currentTarget.setPointerCapture(e.pointerId)
    dragging.current = mode
    movedKey.current = false
    if (mode === 'playhead') seek(clamp(idx(e), start, last))
  }
  function drag(e: Ptr) {
    if (!dragging.current) return
    const i = idx(e)
    if (dragging.current === 'start') {
      const j = clamp(i, 0, last - 2)
      if (key < j) movedKey.current = true
      change({ start: j, ...(key < j ? { key: j } : {}) }, true)
      seek(j)
    } else if (dragging.current === 'end') {
      const j = clamp(i, start + 2, n - 1)
      if (key > j) movedKey.current = true
      change({ end: j === n - 1 ? null : j, ...(key > j ? { key: j } : {}) }, true)
      seek(j)
    } else seek(clamp(i, start, last))
  }
  function restore() {
    change({ key: null, start: Math.min(start, orig), end: orig > last ? orig : r.end })
    seek(orig, true)
  }
  const count = Math.max(1, Math.min(n, Math.floor(sWidth / 44))),
    rows = Math.ceil(n / 10)
  const onKey = (r.key !== null && frame === r.key) || (r.key === null && showOriginal)
  if (!n) return <div className="fine">没有可编辑的时间点。可先查看原片，检查配对是否完整。</div>
  return (
    <div className="live-console">
      <div className="live-options">
        <div className="time-read">
          <span>{(times[frame] ?? 0).toFixed(2)} 秒</span>
          <small>
            第 {frame + 1} / {n} 帧
          </small>
        </div>
        <div className="key-actions">
          <Icon title="上一帧  ←" disabled={frame <= start} onClick={() => seek(frame - 1)}>
            <ChevronLeft size={20} />
          </Icon>
          <button
            className={'set-key' + (onKey ? ' set' : '')}
            disabled={onKey}
            onClick={() => {
              change({ key: frame })
              seek(frame)
            }}
          >
            {onKey && <Check size={16} />}
            {onKey ? (r.key === null ? '原始封面' : '已设为封面') : '设为封面照片'}
          </button>
          <Icon title="下一帧  →" disabled={frame >= last} onClick={() => seek(frame + 1)}>
            <ChevronRight size={20} />
          </Icon>
        </div>
        <button className="text-button original" title="恢复原始高分辨率封面" onClick={restore}>
          <RotateCcw size={15} />
          原始封面
        </button>
      </div>
      <div className="live-rail-line">
        <Icon className="round" title={playing ? '暂停' : '播放选段'} onClick={toggle}>
          {playing ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" />}
        </Icon>
        <div
          className="rail"
          ref={rail}
          onPointerDown={(e) => initiate(e, 'playhead')}
          onPointerMove={drag}
          onLostPointerCapture={() => {
            dragging.current = ''
            if (movedKey.current) {
              notify('封面已移入保留片段，按 Ctrl + Z 可撤销')
              movedKey.current = false
            }
          }}
          role="slider"
          tabIndex={0}
          aria-valuemin={start + 1}
          aria-valuemax={last + 1}
          aria-valuenow={frame + 1}
          aria-label="选择实况照片帧"
        >
          <img
            className="sprite-loader"
            src={media(a, 'strip')}
            alt=""
            onError={() => setLoaded('error')}
            onLoad={() => {
              setLoaded('ready')
              if (rail.current) setWidth(rail.current.clientWidth)
            }}
          />
          {loaded === 'loading' ? (
            <Spinner />
          ) : loaded === 'error' ? (
            <span className="fine">拖动选择帧</span>
          ) : (
            <div className="cells">
              {Array.from({ length: count }, (_, i) => {
                const index = Math.round(((i + 0.5) * n) / count - 0.5)
                return (
                  <div
                    key={i}
                    style={{
                      backgroundImage: 'url(' + media(a, 'strip') + ')',
                      backgroundSize: '1000% ' + rows * 100 + '%',
                      backgroundPosition:
                        ((index % 10) * 100) / 9 +
                        '% ' +
                        (Math.floor(index / 10) * 100) / Math.max(1, rows - 1) +
                        '%',
                    }}
                  />
                )
              })}
            </div>
          )}
          <div className="dim-rail" style={{ width: percent(start) }} />
          <div className="dim-rail right" style={{ width: percent(n - last - 1) }} />
          <div className="trim-box" style={{ left: percent(start), width: percent(last - start + 1) }}>
            <button
              aria-label="修剪开头"
              className="handle left"
              onPointerDown={(e) => initiate(e, 'start')}
            >
              <ChevronRight />
            </button>
            <button
              aria-label="修剪结尾"
              className="handle right"
              onPointerDown={(e) => initiate(e, 'end')}
            >
              <ChevronLeft />
            </button>
          </div>
          <div className="key-dot" title="封面" style={{ left: percent(key + 0.5) }} />
          <div className="head" style={{ left: percent(frame + 0.5) }} />
        </div>
        <Icon
          className="round"
          disabled={!a.sound}
          title={!a.sound ? '源片没有声音' : r.muted ? '保留声音' : '静音实况照片'}
          onClick={() => change({ muted: !r.muted })}
        >
          {r.muted || !a.sound ? <VolumeX size={19} /> : <Volume2 size={19} />}
        </Icon>
      </div>
      <div className="trim-meta">
        <span>{times[start].toFixed(2)}</span>
        <span>选段 {(endTime - times[start]).toFixed(2)} 秒</span>
        <span>{endTime.toFixed(2)}</span>
      </div>
    </div>
  )
}
