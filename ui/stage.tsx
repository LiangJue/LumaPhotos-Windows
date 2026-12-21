import React, { useEffect, useRef, useState, type ReactNode, type PointerEvent as Ptr } from 'react'
import { FileWarning } from 'lucide-react'
import { clamp, media, needColor, type Recipe, type Item, type Info } from './model'
import { Tone, useSize, Spinner } from './common'
import { CropArea, type Change } from './controls'

/** The same oriented crop container is used for both halves. Transforms are
 * relative to the image, so resizing doesn't invalidate an edit. */
type StageProps = {
  longExposure: boolean
  item: Item
  info: Info | null
  r: Recipe
  videoRef: React.RefObject<HTMLVideoElement | null>
  videoOn: boolean
  videoReady: boolean
  videoError: boolean
  onReady: () => void
  onError: () => void
  onEnded: () => void
  hold: (v: boolean) => void
  change: Change
  cropping: boolean
  editing: boolean
  onClick: () => void
  children?: ReactNode
  onStep: (dir: number) => void
  posterKey: number | null
  onPosterLoad?: (src: string) => void
}
export function Stage({
  longExposure,
  item,
  info,
  r,
  videoRef,
  videoOn,
  videoReady,
  videoError,
  onReady,
  onError,
  onEnded,
  hold,
  change,
  cropping,
  editing,
  onClick,
  children,
  onStep,
  posterKey,
  onPosterLoad,
}: StageProps) {
  const { ref, w, h } = useSize()
  const [loadedSrc, setLoaded] = useState(''),
    [failedSrc, setBad] = useState('')
  const [zoom, setZoom] = useState(1),
    [position, setPosition] = useState([0, 0])
  const [natural, setNatural] = useState<number | null>(null)
  const [videoRatio, setVideoRatio] = useState(0)
  const drag = useRef<{ x: number; y: number; left: number; top: number; held: boolean } | null>(null),
    timer = useRef(0)
  const click = useRef(0)
  // A frame cover can be cached without the original EXIF dimensions. Use
  // the decoded preview's own aspect until the original is available.
  const originalRatio = info?.w && info.h ? info.w / info.h : 0
  const full = (posterKey === null && natural) || originalRatio || natural || videoRatio || 1
  const ratio = r.turn % 2 === 0 ? full : 1 / full
  const [x, y, cw, ch] = cropping ? [0, 0, 1, 1] : r.crop
  const scale = Math.max(
    0.001,
    Math.min((w - (cropping ? 36 : 0)) / (ratio * cw), (h - (cropping ? 36 : 0)) / ch)
  )
  const fw = ratio * scale,
    fh = scale,
    bw = cw * fw,
    bh = ch * fh
  const transform =
    'translate(-50%, -50%) scaleX(' + (r.flip ? -1 : 1) + ') rotate(' + r.turn * 90 + 'deg)'
  const clip = { width: r.turn % 2 ? fh : fw, height: r.turn % 2 ? fw : fh, transform }
  const visibleVideo = (videoOn || item.kind === 'video') && videoReady
  const showVideo = !!item.seconds && item.seconds <= 600 && item.kind !== 'photo'
  const poster = longExposure
    ? media(item, 'long', Math.round((r.end ?? 0) * 2000 + r.start))
    : media(item, 'photo', posterKey)
  const loaded = loadedSrc === poster,
    bad = failedSrc === poster
  useEffect(() => {
    setZoom(1)
    setPosition([0, 0])
  }, [editing])
  useEffect(
    () => () => {
      clearTimeout(timer.current)
      clearTimeout(click.current)
    },
    []
  )
  function start(e: Ptr<HTMLDivElement>) {
    if (e.button !== 0 || cropping) return
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { x: e.clientX, y: e.clientY, left: position[0], top: position[1], held: false }
    if (item.kind === 'live' && !editing && zoom === 1) {
      timer.current = window.setTimeout(() => {
        if (drag.current) {
          drag.current.held = true
          hold(true)
        }
      }, 235)
    }
  }
  function move(e: Ptr) {
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y
    if (Math.abs(dx) > 10 || Math.abs(dy) > 10) clearTimeout(timer.current)
    if (zoom > 1) {
      const ex = Math.max(0, (bw * zoom - w) / 2),
        ey = Math.max(0, (bh * zoom - h) / 2)
      setPosition([clamp(d.left + dx, -ex, ex), clamp(d.top + dy, -ey, ey)])
    }
  }
  function end(e: Ptr) {
    clearTimeout(timer.current)
    const d = drag.current
    drag.current = null
    if (!d) return
    if (d.held) {
      hold(false)
      return
    }
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y
    if (e.type === 'pointercancel') return
    if (!editing && zoom === 1 && Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.4) {
      onStep(dx > 0 ? -1 : 1)
      return
    }
    if (!editing && Math.abs(dx) < 6 && Math.abs(dy) < 6 && zoom === 1) {
      clearTimeout(click.current)
      click.current = window.setTimeout(onClick, 210)
    }
  }
  return (
    <div
      className="stage"
      ref={ref}
      onWheel={(e) => {
        if (editing) return
        const z = clamp(zoom - e.deltaY * 0.0017, 1, 5)
        setZoom(z)
        if (z === 1) setPosition([0, 0])
      }}
    >
      <Tone id="mainGrade" value={r} />
      <div
        className={'mat' + (zoom > 1 ? ' pan' : '')}
        style={{
          width: bw,
          height: bh,
          overflow: cropping ? 'visible' : 'hidden',
          transform: 'translate(' + position[0] + 'px,' + position[1] + 'px) scale(' + zoom + ')',
        }}
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={end}
        onPointerCancel={end}
        onDoubleClick={() => {
          if (!editing) {
            clearTimeout(click.current)
            setPosition([0, 0])
            setZoom(zoom > 1 ? 1 : 2)
          }
        }}
      >
        <div
          className="uncropped"
          style={{
            width: fw,
            height: fh,
            left: -x * fw,
            top: -y * fh,
            filter: needColor(r) ? 'url(#mainGrade)' : 'none',
          }}
        >
          {!loaded && !bad && (
            <img
              className="frame soft"
              alt=""
              draggable={false}
              style={clip}
              src={media(item, 'thumb', posterKey)}
            />
          )}
          <img
            key={poster}
            className="frame"
            fetchPriority="high"
            draggable={false}
            src={poster}
            alt={item.name}
            onLoad={(e) => {
              setLoaded(poster)
              onPosterLoad?.(poster)
              setBad('')
              setNatural(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight)
            }}
            style={{ ...clip, opacity: loaded && !bad ? 1 : 0 }}
            onError={() => {
              setBad(poster)
              setLoaded('')
            }}
          />
          {showVideo && (
            <video
              ref={videoRef}
              playsInline
              preload="auto"
              src={media(item, 'movie')}
              className="frame clip"
              style={{ ...clip, opacity: visibleVideo ? 1 : 0 }}
              onLoadedMetadata={(e) => {
                const { videoWidth, videoHeight } = e.currentTarget
                if (videoWidth && videoHeight) setVideoRatio(videoWidth / videoHeight)
              }}
              onLoadedData={onReady}
              onError={onError}
              onEnded={onEnded}
            />
          )}
        </div>
        {cropping && loaded && <CropArea value={r.crop} change={change} />}
      </div>
      {((!loaded && !bad) || (videoOn && !videoReady && !videoError)) && (
        <div className="loading-chip">
          <Spinner />
        </div>
      )}
      {bad && !visibleVideo && (
        <div className="broken-state">
          <FileWarning size={42} />
          <span>无法预览此文件</span>
          <small>请检查驱动器连接或文件格式</small>
        </div>
      )}
      {zoom > 1 && (
        <button
          className="zoom-float"
          onClick={() => {
            setPosition([0, 0])
            setZoom(1)
          }}
        >
          {Math.round(zoom * 100)}%　还原
        </button>
      )}
      {children}
    </div>
  )
}
