import React, { useRef, useState, type PointerEvent as Ptr } from 'react'
import {
  Aperture,
  RotateCcw,
  RotateCw,
  FlipHorizontal2,
  Sun,
  SunMedium,
  Moon,
  Contrast,
  Droplets,
  Palette,
  ThermometerSun,
  Crop,
  SlidersHorizontal,
  Blend,
} from 'lucide-react'
import {
  type Box,
  type Item,
  type Recipe,
  type Grade,
  type Slider,
  blank,
  clamp,
  media,
  needColor,
} from './model'
import { Live, Icon, Tone } from './common'

export type Tool = 'live' | 'adjust' | 'styles' | 'crop'
export type Change = (partial: Partial<Recipe>, merge?: boolean) => void
export function ToolBar({
  tool,
  setTool,
  live,
  r,
}: {
  tool: Tool
  setTool: (id: Tool) => void
  live: boolean
  r: Recipe
}) {
  const tools: [Tool, string, React.ReactNode, boolean][] = [
    ['live', '实况', <Live size={25} />, r.key !== null || r.muted || !!r.start || r.end !== null],
    ['adjust', '调整', <SlidersHorizontal />, !!needColor({ ...r, style: 'original' })],
    ['styles', '风格', <Blend />, r.style !== 'original'],
    ['crop', '裁剪', <Crop />, !!(r.turn || r.flip || r.crop[2] < 1 || r.crop[3] < 1)],
  ]
  return (
    <div className="tool-bar">
      {tools.map(([id, label, icon, changed]) =>
        id === 'live' && !live ? null : (
          <button
            key={id}
            title={label}
            aria-pressed={tool === id}
            className={'tool' + (tool === id ? ' on' : '') + (changed ? ' changed' : '')}
            onClick={() => setTool(id)}
          >
            {icon}
            <span>{label}</span>
          </button>
        )
      )}
    </div>
  )
}
export function CropArea({ value, change }: { value: Box; change: Change }) {
  const wrap = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number; from: Box; mode: string } | null>(null)
  const start = (e: Ptr, mode: string) => {
    e.stopPropagation()
    e.preventDefault()
    drag.current = { x: e.clientX, y: e.clientY, from: value, mode }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const move = (e: Ptr) => {
    if (!drag.current || !wrap.current) return
    const rect = wrap.current.getBoundingClientRect()
    const { x, y, from, mode } = drag.current
    const dx = (e.clientX - x) / rect.width,
      dy = (e.clientY - y) / rect.height
    let [l, t, w, h] = from,
      right = l + w,
      bottom = t + h
    if (mode === 'move') {
      change({ crop: [clamp(l + dx, 0, 1 - w), clamp(t + dy, 0, 1 - h), w, h] }, true)
      return
    }
    if (mode.includes('w')) l = clamp(l + dx, 0, right - 0.08)
    if (mode.includes('e')) right = clamp(right + dx, l + 0.08, 1)
    if (mode.includes('n')) t = clamp(t + dy, 0, bottom - 0.08)
    if (mode.includes('s')) bottom = clamp(bottom + dy, t + 0.08, 1)
    change({ crop: [l, t, right - l, bottom - t] }, true)
  }
  return (
    <div
      ref={wrap}
      className="crop-area"
      onPointerMove={move}
      onLostPointerCapture={() => (drag.current = null)}
    >
      <div
        className="crop-box"
        style={{
          left: value[0] * 100 + '%',
          top: value[1] * 100 + '%',
          width: value[2] * 100 + '%',
          height: value[3] * 100 + '%',
        }}
        onPointerDown={(e) => start(e, 'move')}
      >
        {['nw', 'ne', 'se', 'sw', 'n', 's', 'w', 'e'].map((k) => (
          <span key={k} className={'crop-grip ' + k} onPointerDown={(e) => start(e, k)} />
        ))}
      </div>
    </div>
  )
}
export function CropControls({ r, change, aspect }: { r: Recipe; change: Change; aspect: number }) {
  const ratio = (n: number) => {
    const w = Math.min(1, n / aspect),
      h = Math.min(1, aspect / n)
    change({ crop: [(1 - w) / 2, (1 - h) / 2, w, h] })
  }
  const rotate = (dir: number) => {
    const [x, y, w, h] = r.crop
    const clockwise = r.flip ? dir < 0 : dir > 0
    const round0 = (k: number) => Math.max(0, k)
    change({
      turn: (r.turn + dir + 4) % 4,
      crop: clockwise ? [round0(1 - y - h), x, h, w] : [y, round0(1 - x - w), h, w],
    })
  }
  return (
    <div className="crop-controls">
      <div className="toolbar-line">
        <Icon title="向左旋转" onClick={() => rotate(-1)}>
          <RotateCcw />
        </Icon>
        <Icon title="向右旋转" onClick={() => rotate(1)}>
          <RotateCw />
        </Icon>
        <Icon
          title="水平翻转"
          className={r.flip ? 'gold' : ''}
          onClick={() =>
            change({
              flip: !r.flip,
              crop: [Math.max(0, 1 - r.crop[0] - r.crop[2]), r.crop[1], r.crop[2], r.crop[3]],
            })
          }
        >
          <FlipHorizontal2 />
        </Icon>
        <span className="line-divider" />
        <button
          className="text-button"
          onClick={() => change({ turn: 0, flip: false, crop: [0, 0, 1, 1] })}
        >
          还原裁剪
        </button>
      </div>
      <div className="ratios">
        <button onClick={() => change({ crop: [0, 0, 1, 1] })}>原始</button>
        {[
          [1, 1],
          [4, 3],
          [3, 4],
          [16, 9],
          [9, 16],
        ].map(([x, y]) => (
          <button
            key={x + '/' + y}
            aria-label={'裁剪为 ' + x + ':' + y}
            className={Math.abs((r.crop[2] * aspect) / r.crop[3] - x / y) < 0.0001 ? 'chosen' : ''}
            onClick={() => ratio(x / y)}
          >
            {x}:{y}
          </button>
        ))}
      </div>
      <small>拖移边缘自由裁剪，拖动画面内的方框调整位置。</small>
    </div>
  )
}
const controls: [Slider, string, React.ReactNode][] = [
  ['exposure', '曝光', <Aperture />],
  ['brightness', '亮度', <Sun />],
  ['highlights', '高光', <SunMedium />],
  ['shadows', '阴影', <Moon />],
  ['contrast', '对比度', <Contrast />],
  ['saturation', '饱和度', <Droplets />],
  ['warmth', '色温', <ThermometerSun />],
  ['tint', '色调', <Palette />],
]
export function Adjust({ r, change }: { r: Recipe; change: Change }) {
  const [k, setK] = useState<Slider>('exposure')
  const currentName = controls.find((x) => x[0] === k)![1]
  return (
    <div className="adjust">
      <div className="adjust-name">
        {currentName}{' '}
        <button onClick={() => change({ [k]: 0 })} title="复位此项" className="number">
          {r[k] > 0 ? '+' : ''}
          {r[k]}
        </button>
      </div>
      <div className="sliders">
        {controls.map(([id, label, icon]) => (
          <button
            key={id}
            title={label}
            aria-label={label}
            className={(id === k ? 'current ' : '') + (r[id] !== 0 ? 'altered' : '')}
            onClick={() => setK(id)}
            onDoubleClick={() => change({ [id]: 0 })}
          >
            {icon}
          </button>
        ))}
      </div>
      <div className="dial" style={{ '--at': (r[k] + 100) / 2 + '%' } as React.CSSProperties}>
        <i />
        <input
          type="range"
          aria-label={'调节' + currentName}
          min={-100}
          max={100}
          step={1}
          value={r[k]}
          onChange={(e) => change({ [k]: +e.target.value }, true)}
          onDoubleClick={() => change({ [k]: 0 })}
        />
      </div>
    </div>
  )
}
export function Styles({ a, r, change }: { a: Item; r: Recipe; change: Change }) {
  const preset: [Grade, string][] = [
    ['original', '原片'],
    ['vivid', '鲜明'],
    ['amber', '暖阳'],
    ['cool', '清冷'],
    ['cinema', '电影'],
    ['noir', '黑白'],
  ]
  return (
    <div className="styles">
      {preset.map(([id, n]) => (
        <button key={id} aria-pressed={r.style === id} onClick={() => change({ style: id })}>
          <Tone id={'tone' + id} value={{ ...blank, style: id }} />
          <img
            alt=""
            src={media(a)}
            style={{ filter: id === 'original' ? 'none' : 'url(#tone' + id + ')' }}
          />
          {n}
        </button>
      ))}
    </div>
  )
}
