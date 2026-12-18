import { useState } from 'react'
import {
  Check,
  Trash2,
  RotateCcw,
  AlertTriangle,
  Undo2,
  FileImage,
  FolderOpen,
  ShieldCheck,
} from 'lucide-react'
import { type Item, sizeText } from './model'
import { Modal, Thumb } from './common'
import { type Stored, type Plan, type Review, usePage, toggleSet } from './cleanModel'

export function RemovedThumb({ entry, g }: { entry: Stored; g: number }) {
  const [failed, fail] = useState(false)
  return failed ? (
    <FileImage size={23} />
  ) : (
    <img
      loading="lazy"
      alt={entry.name}
      onError={() => fail(true)}
      src={'clean/thumb/' + entry.id + '?g=' + g}
    />
  )
}

export function RecycleList({ items, g, review }: { items: Stored[]; g: number; review: Review }) {
  const [sel, choose] = useState(new Set<string>())
  const [peek, setPeek] = useState<Stored | null>(null)
  const page = usePage('trash', items.length, 50)
  const selected = items.filter((a) => sel.has(a.id))
  const total = selected.reduce((s, a) => s + a.size, 0)
  const part = items.slice(page.first, page.first + 50)
  const whole = part.every((a) => sel.has(a.id))
  function selectPage() {
    const next = new Set(sel)
    part.forEach((a) => {
      if (whole) next.delete(a.id)
      else next.add(a.id)
    })
    choose(next)
  }
  return (
    <section className="clean-inner">
      <div className="clean-row">
        <h2>原盘回收区</h2>
        <div className="grow" />
        {page.pager}
        {part.length > 0 && (
          <button className="text-button" onClick={selectPage}>
            {whole ? '取消本页' : '选择本页'}
          </button>
        )}
      </div>
      <div className="clean-note">
        <ShieldCheck size={16} />
        仅列出已载入来源的回收记录，文件保留在原盘，不会自动清空。永久删除后才会释放空间。
      </div>
      {!items.length ? (
        <div className="clean-empty">
          <Trash2 />
          <h2>最近删除为空</h2>
          <p>移除的照片会在这里等你确认。恢复时会放回原目录。</p>
        </div>
      ) : (
        <div className="basket" key={page.index}>
          {part.map((a) => (
            <div className={'basket-row' + (sel.has(a.id) ? ' selected' : '')} key={a.id}>
              <button
                className="basket-tick"
                aria-pressed={sel.has(a.id)}
                title="选择回收项目"
                onClick={() => choose(toggleSet(sel, a.id))}
              >
                {sel.has(a.id) && <Check size={17} />}
              </button>
              <button className="trash-thumb" title="查看缩略图与路径" onClick={() => setPeek(a)}>
                <RemovedThumb entry={a} g={g} />
              </button>
              <button className="row-name" onClick={() => choose(toggleSet(sel, a.id))}>
                <strong>{a.name}</strong>
                <small title={a.rootPath + '\n' + a.paths.join('\n')}>
                  {a.rootPath}
                  {a.folder === '.' ? '' : '\\' + a.folder}　·　{a.paths.length} 个文件
                </small>
              </button>
              <div className="basket-details">
                {sizeText(a.size)}
                <small>{a.removed.slice(0, 16).replace('T', ' ')} 移除</small>
              </div>
              <button className="mini blue" onClick={() => review('restore', [a.id])}>
                <Undo2 size={16} />
                恢复
              </button>
            </div>
          ))}
          {page.count > 1 && <div className="page-base">{page.pager}</div>}
        </div>
      )}
      <footer className="clean-actions">
        <div>
          <strong>已选 {selected.length} 项</strong>
          <small>{selected.length > 6000 ? '每次最多选择 6,000 项' : sizeText(total)}</small>
        </div>
        {selected.length > 0 && (
          <button className="text-button" onClick={() => choose(new Set())}>
            取消选择
          </button>
        )}
        <div className="grow" />
        <button
          className="text-button red"
          disabled={!selected.length || selected.length > 6000}
          onClick={() =>
            review(
              'purge',
              selected.map((a) => a.id)
            )
          }
        >
          永久删除所选
        </button>
        <button
          className="primary"
          disabled={!selected.length || selected.length > 6000}
          onClick={() =>
            review(
              'restore',
              selected.map((a) => a.id)
            )
          }
        >
          <RotateCcw size={17} />
          恢复所选
        </button>
      </footer>
      {peek && (
        <Modal caption="原位置与关联文件" close={() => setPeek(null)}>
          <div className="bin-preview">
            <RemovedThumb entry={peek} g={g} />
          </div>
          <p className="fileloc">{peek.rootPath}</p>
          {peek.paths.map((p) => (
            <p key={p} className="fileloc">
              {p}
            </p>
          ))}
          <button
            className="primary wide"
            onClick={() => {
              setPeek(null)
              review('restore', [peek.id])
            }}
          >
            恢复到原位置
          </button>
        </Modal>
      )}
    </section>
  )
}
export function ConfirmPlan({
  plan,
  items,
  g,
  root,
  close,
  save,
  review,
}: {
  review: Review
  plan: Plan
  items: Map<string, Item>
  g: number
  root: string
  close: () => void
  save: (phrase: string) => void
}) {
  const [phrase, type] = useState('')
  const [spare, setSpare] = useState(new Set<string>())
  const purge = plan.op === 'purge',
    restore = plan.op === 'restore',
    trash = plan.op === 'trash'
  const count = plan.items.length,
    words = '删除' + count + '项'
  const page = usePage(plan.token, count, 24)
  const list = plan.items.slice(page.first, page.first + 24)
  const verb = trash ? '移入最近删除' : restore ? '恢复到原位置' : '永久删除'
  const roots = Array.from(new Set(plan.items.map((a) => a.rootPath || root)))
  return (
    <Modal caption={verb + '？'} className="confirm-plan" close={close}>
      <p className="plan-count">
        {count} 个项目　·　{plan.fileCount} 个文件　·　{sizeText(plan.size)}
      </p>
      <p className="fileloc source-location" title={roots.join('\n')}>
        <FolderOpen size={14} />
        <span>
          {roots.length === 1 ? roots[0] : roots.length + ' 个来源 · 各自保留在原盘，逐个来源处理'}
        </span>
      </p>
      {!!plan.albums?.length && (
        <div className="affected-albums">
          <strong>
            {trash ? '会从这些相簿暂时移出' : restore ? '会回到这些相簿' : '将永久解除这些相簿中的引用'}
          </strong>
          <div>
            {plan.albums.map((a, i) => (
              <span key={i}>
                {a.name} · {a.count} 项
              </span>
            ))}
          </div>
        </div>
      )}
      {!!plan.journeys?.length && (
        <div className="affected-albums affected-journeys">
          <strong>
            {trash ? '会从这些旅程暂时移出' : restore ? '会回到这些旅程' : '将永久解除这些旅程中的引用'}
          </strong>
          <div>
            {plan.journeys.map((a, i) => (
              <span key={i}>
                {a.name} · {a.count} 项
              </span>
            ))}
          </div>
        </div>
      )}
      <div className="plan-list" key={page.index}>
        {list.map((a) => (
          <div key={a.id} className={'plan-row' + (spare.has(a.id) ? ' spared' : '')}>
            <div className="trash-thumb">
              {trash && items.get(a.id) ? (
                <Thumb a={items.get(a.id)!} />
              ) : (
                <RemovedThumb entry={a} g={g} />
              )}
            </div>
            <div>
              {roots.length > 1 && <small className="fileloc plan-root">{a.rootPath}</small>}
              {a.paths.map((path) => (
                <small className="fileloc" key={path}>
                  {path}
                </small>
              ))}
            </div>
            <span>{sizeText(a.size)}</span>
            {trash && (
              <button
                className="spare-toggle"
                aria-pressed={spare.has(a.id)}
                title={spare.has(a.id) ? '重新列入清单' : '不移除这一张'}
                onClick={() => setSpare(toggleSet(spare, a.id))}
              >
                {spare.has(a.id) ? '已保留' : '保留'}
              </button>
            )}
          </div>
        ))}
      </div>
      {page.count > 1 && <div className="page-base">{page.pager}</div>}
      {trash && (
        <p className="fine">
          将把列出的原件移至各自来源的 .luma-trash，实况和关联附件一起移动。可恢复，暂不释放空间。
        </p>
      )}
      {restore && <p className="fine">恢复到上面的原位置。遇到同名文件会停止，不会覆盖。</p>}
      {purge && (
        <>
          <p className="bad">文件将从硬盘永久删除，无法通过流光恢复。请先核对清单和备份。</p>
          <label className="purge-label">
            输入 <b>{words}</b> 确认
            <input
              className="clean-input"
              autoComplete="off"
              value={phrase}
              onChange={(e) => type(e.target.value)}
              aria-label="永久删除确认文字"
            />
          </label>
        </>
      )}
      <div className="confirm-footer">
        <button className="secondary" onClick={close}>
          取消
        </button>
        {spare.size ? (
          <button
            className="primary"
            onClick={() => {
              if (spare.size === count) close()
              else
                review(
                  'trash',
                  plan.items.filter((a) => !spare.has(a.id)).map((a) => a.id),
                  [...(plan.keep || []), ...spare]
                )
            }}
          >
            {spare.size === count
              ? '全部保留，取消移除'
              : '重新核对剩余 ' + (count - spare.size) + ' 项'}
          </button>
        ) : (
          <button
            disabled={purge && phrase !== words}
            className={restore ? 'primary' : 'danger-cta'}
            onClick={() => save(phrase)}
          >
            {purge ? (
              <AlertTriangle size={17} />
            ) : restore ? (
              <RotateCcw size={17} />
            ) : (
              <Trash2 size={17} />
            )}
            {verb} {count} 项
          </button>
        )}
      </div>
    </Modal>
  )
}
