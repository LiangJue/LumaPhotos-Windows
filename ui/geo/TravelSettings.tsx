import { useEffect, useMemo, useState } from 'react'
import { Check, House, MapPin, Plus, Search, X } from 'lucide-react'
import { Icon, Modal, Spinner } from '../common'
import type { Notify } from '../model'
import type { HomeCity, PlaceStore, TravelPrefs } from '../places'
import { gazetteer, type Names } from './tiles'
import './travel.css'

const choices = [
  ['balanced', '标准', '保留旅行和一日游，过滤短暂路过'],
  ['nearby', '包括短途', '收录常住范围外半小时以上的行程'],
  ['overnight', '只看跨日', '跨过日期且拍摄跨度至少 6 小时'],
] as const
const normalized = (text: string) =>
  text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f\s]/g, '')
const regionNames = new Intl.DisplayNames(['zh-CN'], { type: 'region' })
const area = (code: string) => (/^[A-Z]{2}$/.test(code) ? regionNames.of(code) || code : '')
function CitySelector({
  value,
  change,
  pref,
}: {
  value: HomeCity[]
  change: (v: HomeCity[]) => void
  pref: TravelPrefs
}) {
  const [query, search] = useState('')
  const [names, arrived] = useState<Names>()
  const [error, fail] = useState(false)
  useEffect(() => {
    let active = true
    gazetteer()
      .then((data) => {
        if (active) arrived(data)
      })
      .catch(() => {
        if (active) fail(true)
      })
    return () => {
      active = false
    }
  }, [])
  const candidates = useMemo(() => {
    const selected = new Set(value.map((c) => c.id))
    const choices: HomeCity[] = []
    const q = normalized(query)
    for (const c of pref.candidates) {
      if (!selected.has(c.id) && normalized(c.name).includes(q)) {
        choices.push(c)
        selected.add(c.id)
      }
    }
    if (q && names) {
      for (const [, , name, , original, ascii, , code] of names.cities) {
        const [id, local] = names.hierarchy.parents[original] || [original, '']
        const area = names.hierarchy.cities[id]
        if (
          !selected.has(id) &&
          [area?.[0], area?.[2], local, name, ascii].some(
            (value) => value && normalized(value).includes(q)
          )
        ) {
          choices.push({ id, name: area?.[0] || name, country: area?.[1] || code || '' })
          selected.add(id)
          if (choices.length >= 20) break
        }
      }
    }
    return choices.slice(0, 20)
  }, [value, pref.candidates, query, names])
  return (
    <div className="home-selector">
      <div className="selected-homes">
        {value.map((c) => (
          <button
            key={c.id}
            className="mini"
            title={'移除' + c.name}
            onClick={() => change(value.filter((row) => row.id !== c.id))}
          >
            {c.name}
            {area(c.country) && <small>{area(c.country)}</small>} <X size={14} />
          </button>
        ))}
        {!value.length && <span>选择你常住的城市，可选多处</span>}
      </div>
      <div className="geo-search">
        <Search size={16} />
        <input
          aria-label="搜索常住城市"
          value={query}
          placeholder="城市名、拼音或英文名"
          onChange={(e) => search(e.target.value)}
        />
        {query && (
          <Icon title="清空城市搜索" onClick={() => search('')}>
            <X size={14} />
          </Icon>
        )}
      </div>
      <div className="home-options">
        {candidates.map((c) => (
          <button
            key={c.id}
            disabled={value.length >= 8}
            className="home-option"
            onClick={() => {
              change([...value, c])
              search('')
            }}
          >
            <MapPin size={15} />
            <strong>{c.name}</strong>
            <small>
              {area(c.country)}
              {c.days ? ' · 拍过 ' + c.days + ' 天' : ''}
            </small>
            <Plus size={15} />
          </button>
        ))}
        {!candidates.length && (
          <p>
            {error
              ? '离线地名不可用，可从已拍摄城市中选择。'
              : !names
                ? '正在加载离线城市…'
                : query
                  ? '没有找到城市，试试拼音或英文名。'
                  : '输入名称搜索其他城市。'}
          </p>
        )}
      </div>
    </div>
  )
}

export function TravelSettings({
  geo,
  pref,
  close,
  saved,
  notify,
}: {
  geo: PlaceStore
  pref: TravelPrefs
  close: () => void
  saved: () => void
  notify: Notify
}) {
  const [mode, select] = useState(pref.mode)
  const [radius, distance] = useState(pref.radius)
  const [style, level] = useState(pref.sensitivity)
  const [restore, reset] = useState(false)
  const [cities, change] = useState(pref.homes.filter((h) => !!h.id))
  const auto = mode === 'auto'
  const city = pref.inferred
  async function apply() {
    const result = await geo.apply({
      op: 'preferences',
      mode,
      cities: auto ? [] : cities.map((c) => c.id),
      radius,
      sensitivity: style,
      restore,
    })
    if (result) {
      saved()
      notify('旅程已更新，地图仍保留全部拍摄点')
    }
  }
  return (
    <Modal
      caption="旅程设置"
      close={() => {
        if (!geo.busy) close()
      }}
      className="geo-dialog travel-settings"
    >
      <div className="travel-options-scroll">
        <div className="home-heading">
          <h3>
            <House size={18} />
            常住地
          </h3>
          <div className="segdark">
            <button className={auto ? 'chosen' : ''} onClick={() => select('auto')}>
              自动识别
            </button>
            <button className={auto ? '' : 'chosen'} onClick={() => select('manual')}>
              自己选择
            </button>
          </div>
        </div>
        {auto ? (
          <div className="home-detected">
            {city ? (
              <>
                <strong>{city.name}</strong>
                <span>
                  {city.months} 个月 · {city.days} 个拍摄日
                </span>
              </>
            ) : (
              <strong>尚未确定常住地</strong>
            )}
            <p>
              {city
                ? '按反复拍摄的天数、周数和月份判断，同一天拍很多张也只计一天。'
                : '跨周、跨月的记录还不足或几个城市都很常去。你可以自己选择。'}
            </p>
          </div>
        ) : (
          <CitySelector value={cities} change={change} pref={pref} />
        )}
        <div className="home-radius">
          <label htmlFor="home-radius">日常活动范围</label>
          <select
            id="home-radius"
            className="clean-input"
            value={radius}
            onChange={(e) => distance(Number(e.target.value))}
          >
            {[0, 10, 25, 40, 60, 100].map((r) => (
              <option key={r} value={r}>
                {r ? '同城及市中心周围 ' + r + ' 公里' : '仅匹配到同一城市的照片'}
              </option>
            ))}
          </select>
        </div>
        <p className="fine">
          常住地照片仍在地图显示。离开后开始一段旅程，回到日常活动范围时结束。距离从离线城市中心算起。
        </p>
        <h3>哪些出行值得回顾</h3>
        <div className="travel-choice">
          {choices.map(([key, label, note]) => (
            <button key={key} aria-pressed={key === style} onClick={() => level(key)}>
              <strong>{label}</strong>
              <span>{note}</span>
              {key === style && <Check size={16} />}
            </button>
          ))}
        </div>
        {pref.ignored > 0 && (
          <label className="geo-check">
            <input type="checkbox" checked={restore} onChange={(e) => reset(e.target.checked)} />
            重新显示已忽略的 {pref.ignored} 段建议
          </label>
        )}
        <p className="fine">只更新自动建议，你整理过的旅程和存过的相簿不会变。设置保存在本机。</p>
      </div>
      <div className="geo-dialog-actions">
        <button className="secondary" disabled={geo.busy} onClick={close}>
          取消
        </button>
        <button
          className="primary apply-travel"
          disabled={geo.busy || (!auto && !cities.length)}
          onClick={apply}
        >
          {geo.busy ? <Spinner label="正在整理" /> : '应用并重新整理'}
        </button>
      </div>
    </Modal>
  )
}
