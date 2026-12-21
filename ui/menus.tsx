import { useEffect, useState } from 'react'
import {
  BookOpen,
  Grid2x2,
  Keyboard,
  Layers,
  Maximize,
  RefreshCw,
  ArrowUpDown,
  Check,
} from 'lucide-react'
import { api, type Item, type Status, type Notify, prettyError } from './model'
import { Row, Modal } from './common'
import { countTypes, filtered, filterKeys, names, isShots, type View } from './browse'
import { glyph } from './collections'

export function DateControls({ v, change }: { v: View; change: (p: Partial<View>) => void }) {
  return (
    <>
      <select value={v.age} aria-label="按日期筛选" onChange={(e) => change({ age: e.target.value })}>
        <option value="all">全部时间</option>
        <option value="30">30 天前</option>
        <option value="90">90 天前</option>
        <option value="180">半年以前</option>
        <option value="365">一年前</option>
        <option value="date">指定日期前</option>
      </select>
      {v.age === 'date' && (
        <input
          type="date"
          className="clean-input"
          aria-label="截止日期（不含当天）"
          value={v.date}
          onChange={(e) => change({ date: e.target.value })}
        />
      )}
    </>
  )
}
export function FilterMenu({
  v,
  base,
  change,
  close,
}: {
  v: View
  base: Item[]
  change: (p: Partial<View>) => void
  close: () => void
}) {
  const [draft, set] = useState(v)
  // Count the same period and draft date range that Apply will use.
  const counts = countTypes(filtered(base, { ...draft, filter: 'all' }))
  return (
    <Modal caption="排序和筛选" close={close} className="filter-menu">
      <div className="pref-block">
        {v.source !== 'album' && (
          <Row
            icon={<ArrowUpDown />}
            label={draft.ascending ? '最早在前' : '最新在前'}
            sub="点按切换顺序"
            onClick={() => set({ ...draft, ascending: !draft.ascending })}
          />
        )}
        <div className="clean-row">
          <DateControls v={draft} change={(p) => set({ ...draft, ...p })} />
        </div>
      </div>
      <h4>{v.source === 'all' ? '媒体和标记' : '在当前集合中筛选'}</h4>
      <div className="pref-block filter-options">
        {filterKeys
          .filter((k) => k === 'all' || k !== v.source)
          .map((k) => (
            <Row
              key={k}
              label={(k === 'all' ? '不限类型' : names[k]) + ' · ' + counts[k].toLocaleString()}
              icon={glyph[k]}
              checked={k === draft.filter}
              onClick={() => set({ ...draft, filter: k, maybe: v.source === 'screens' && draft.maybe })}
            />
          ))}
      </div>
      {isShots(draft) && (
        <p className="fine">截屏与待辨认分开查看。只有目录月份时，会排除截止日期所在的整个月。</p>
      )}
      <div className="custom-buttons">
        <button
          className="text-button"
          onClick={() => {
            change({ filter: 'all', maybe: false, age: 'all' })
            close()
          }}
        >
          清除筛选
        </button>
        <span className="grow" />
        <button
          className="primary apply-filter"
          disabled={draft.age === 'date' && !draft.date}
          onClick={() => {
            change(draft)
            close()
          }}
        >
          <Check size={16} />
          应用
        </button>
      </div>
    </Modal>
  )
}
export function Menus({
  menu,
  setMenu,
  status,
  folder,
  notify,
}: {
  menu: string
  setMenu: (t: string) => void
  status: Status
  folder: (op: string, id?: string) => void
  notify: Notify
}) {
  const [cache, setCache] = useState('')
  function help() {
    api('reveal', { help: true }).catch((e) => notify(prettyError(e)))
  }
  function cacheState(clear = false) {
    api('cache', { clear })
      .then((v) => {
        setCache(v.mb + ' MB')
        if (clear) notify('已清理空闲的预览缓存')
      })
      .catch((e) => notify(prettyError(e)))
  }
  useEffect(() => {
    if (menu === 'more') cacheState()
  }, [menu])
  return (
    <>
      {menu === 'more' && (
        <Modal caption="更多选项" close={() => setMenu('')}>
          <div className="pref-block">
            <Row
              icon={<RefreshCw />}
              label="重新扫描"
              sub={
                status.skipped ? '有 ' + status.skipped + ' 项无法访问' : '更新当前文件夹中的照片和视频'
              }
              onClick={() => {
                setMenu('')
                folder('refresh')
              }}
            />
            <Row
              icon={<Maximize />}
              label="切换全屏"
              sub="F11"
              onClick={() => {
                setMenu('')
                api('fullscreen', {})
              }}
            />
            <Row icon={<Keyboard />} label="键盘快捷键" onClick={() => setMenu('keys')} />
            <Row icon={<BookOpen />} label="使用说明" onClick={help} />
            <Row
              icon={<Layers />}
              label="iPhone 照片功能地图"
              sub="搜索 60 个主题，直接查看对应的操作步骤"
              onClick={() => api('reveal', { help: 'roadmap' }).catch((e) => notify(e.message))}
            />
          </div>
          <div className="pref-block">
            <Row
              icon={<Grid2x2 />}
              label={'清理预览缓存   ' + cache}
              sub="保留原片、收藏和编辑记录"
              onClick={() => {
                cacheState(true)
              }}
            />
          </div>
          <p className="fine">流光相册 0.5.7　·　实况快看</p>
        </Modal>
      )}
      {menu === 'keys' && (
        <Modal caption="键盘快捷键" close={() => setMenu('')}>
          <div className="pref-block keyboard">
            {Object.entries({
              打开文件夹: 'Ctrl + O',
              打开照片或视频: 'Ctrl + Shift + O',
              搜索当前范围: 'Ctrl + F',
              选择模式全选或清空: 'Ctrl + A',
              连续选择: 'Shift + 单击',
              选片大图勾选或勾选并前进: '空格 / Delete',
              比较首选或多留右图: '1 / 2 / K',
              重新扫描: 'F5',
              '浏览上一张 / 下一张': '←   →',
              '播放实况 / 暂停': '空格',
              '收藏 / 查看信息 / 编辑': 'F   I   E',
              编辑时逐帧定位: '←   →',
              设为封面: 'K',
              '撤销 / 重做': 'Ctrl + Z   /   Ctrl + Y',
              完成编辑: 'Ctrl + S',
              返回: 'Esc',
              全屏: 'F11',
            }).map(([k, v]) => (
              <div key={k}>
                {k}
                <kbd>{v}</kbd>
              </div>
            ))}
          </div>
        </Modal>
      )}
    </>
  )
}
