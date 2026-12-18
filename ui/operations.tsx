import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Undo2, X } from 'lucide-react'
import { Icon, Modal, Spinner } from './common'
import { api, type Item, type Status, type Notify, prettyError } from './model'
import { Compare } from './compare'
import { ConfirmPlan } from './recovery'
import { useMatches } from './matches'
import {
  type PhotoSet,
  type Review,
  type Stored,
  type Plan,
  type Result,
  type ActionState,
  protectedText,
} from './cleanModel'
import './organizer.css'

type Props = {
  s: Status
  items: Item[]
  notify: Notify
  folder: (op: string) => void
  reload: () => Promise<void>
  inBin: boolean
  needCounts: boolean
  within?: string
  afterChange: () => void
}
export function usePhotoActions({
  s,
  items,
  notify,
  folder,
  reload,
  inBin,
  needCounts,
  within,
  afterChange,
}: Props) {
  const [comparison, compare] = useState<PhotoSet | null>(null)
  const [removed, bin] = useState<Stored[] | null>(null)
  const [total, setTotal] = useState<number | null>(null)
  const [binError, binFailed] = useState('')
  const [plan, ask] = useState<Plan | null>(null)
  const [busy, working] = useState(''),
    [job, progress] = useState<ActionState>()
  const [last, undo] = useState<Result | null>(null)
  const [trouble, warning] = useState('')
  const [demo, explain] = useState(false)
  const session = useMatches(s.generation, notify, within, s.phase === 'ready')
  const map = useMemo(() => new Map(items.map((a) => [a.id, a])), [items])
  const prevent = useRef(false)
  const request = useRef(0)
  const getTrash = useCallback(
    async (full: boolean) => {
      const seq = ++request.current
      try {
        const data = await api<number | Stored[]>(
          'clean/trash?g=' + s.generation + (full ? '' : '&count=1')
        )
        if (seq !== request.current) return
        if (typeof data === 'number') setTotal(data)
        else {
          bin(data)
          setTotal(data.length)
        }
        binFailed('')
      } catch (e) {
        if (seq !== request.current) return
        binFailed(prettyError(e))
        setTotal(null)
        bin(null)
      }
    },
    [s.generation]
  )
  useEffect(() => {
    if (inBin) getTrash(true)
    else {
      bin(null)
      if (needCounts) getTrash(false)
    }
    return () => {
      request.current++
    }
  }, [inBin, needCounts, getTrash])
  useEffect(() => {
    if (!last || trouble) return
    const id = setTimeout(() => undo(null), 12000)
    return () => clearTimeout(id)
  }, [last, trouble])
  const review: Review = async (op, ids, keep = []) => {
    if (prevent.current) return
    if (s.demo && !s.practice) {
      explain(true)
      return
    }
    prevent.current = true
    try {
      working('正在核对原文件和关联附件')
      const proposal = await api<Plan>('clean/review', { g: s.generation, op, ids, keep })
      ask({ ...proposal, keep })
    } catch (e) {
      ask(null)
      warning(prettyError(e))
    } finally {
      working('')
      prevent.current = false
    }
  }
  async function save(phrase: string) {
    if (!plan || prevent.current) return
    prevent.current = true
    ask(null)
    undo(null)
    working(
      plan.op === 'trash'
        ? '正在移入最近删除'
        : plan.op === 'restore'
          ? '正在恢复原文件'
          : '正在处理已确认的文件'
    )
    try {
      let work = await api<ActionState>('clean/commit', { token: plan.token, phrase })
      const jid = work.id
      while (work.active) {
        progress(work)
        await new Promise((done) => setTimeout(done, 200))
        work = await api<ActionState>('clean/job')
        if (jid !== work.id) throw new Error('操作已结束，请刷新核对。')
      }
      if (work.error || !work.result) throw new Error(work.error || '操作未返回结果')
      const res = work.result
      // Close the comparison before refreshing, so no stale ID can be acted on.
      compare(null)
      afterChange()
      if (res.refresh) {
        folder('refresh')
        return
      }
      await Promise.all([reload(), getTrash(inBin), session.refresh()])
      if (res.failed?.length)
        warning(
          '已处理 ' +
            res.entries.length +
            ' 项，另有 ' +
            res.failed.length +
            ' 项未完成。请核对原目录和最近删除。\n' +
            res.failed.slice(0, 4).join('\n')
        )
      if (res.op === 'trash') undo(res)
      else
        notify(
          res.op === 'restore'
            ? '已恢复 ' + res.entries.length + ' 个项目'
            : '已永久删除 ' + res.entries.length + ' 个项目'
        )
    } catch (e) {
      warning(prettyError(e))
      await getTrash(inBin)
    } finally {
      working('')
      progress(undefined)
      prevent.current = false
    }
  }
  const blocked = !!(busy || plan || trouble || demo)
  const overlay = (
    <>
      {comparison && (
        <div className="compare-layer" inert={blocked}>
          <Compare
            group={comparison}
            photos={map}
            review={review}
            notify={notify}
            exit={() => compare(null)}
            skip={async () => {
              await session.action({ op: 'skip', id: comparison.id, skip: !comparison.skip })
              compare(null)
            }}
          />
        </div>
      )}
      {last && !comparison && !blocked && (
        <div className="undo-note" role="status">
          <span>已移入最近删除 {last.entries.length} 项</span>
          <button onClick={() => review('restore', last.entries)}>
            <Undo2 size={16} />
            撤销
          </button>
          <Icon title="关闭提示" onClick={() => undo(null)}>
            <X size={14} />
          </Icon>
        </div>
      )}
      {plan && !busy && (
        <ConfirmPlan
          key={plan.token}
          review={review}
          plan={plan}
          items={map}
          g={s.generation}
          root={s.path || ''}
          close={() => ask(null)}
          save={save}
        />
      )}
      {busy && (
        <div className="scrim working-modal" role="status">
          <div className="panel">
            <Spinner label={busy} />
            {job?.total ? (
              <>
                <progress value={job.done} max={job.total} />
                <span>
                  {job.done} / {job.total}
                </span>
              </>
            ) : null}
            <p className="fine">完成前请勿拔出硬盘。</p>
          </div>
        </div>
      )}
      {trouble && (
        <Modal caption="请检查文件" close={() => warning('')}>
          <p className="fileloc">{trouble}</p>
          <button className="secondary wide" onClick={() => warning('')}>
            知道了
          </button>
        </Modal>
      )}
      {demo && (
        <Modal caption="体验图库中的原件已保护" close={() => explain(false)}>
          <p>可以用独立练习样张试用选择、移除和恢复。{protectedText}</p>
          <button className="primary wide" onClick={() => folder('practice')}>
            打开整理练习
          </button>
        </Modal>
      )}
    </>
  )
  return {
    session,
    review,
    compare,
    map,
    removed,
    total,
    binError,
    retry: () => getTrash(true),
    overlay,
    blocked,
    comparing: !!comparison,
  }
}
