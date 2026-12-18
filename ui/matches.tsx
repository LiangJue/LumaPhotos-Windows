import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  CheckCheck,
  CopyCheck,
  LoaderCircle,
  Pause,
  RefreshCw,
  ScanSearch,
  SkipForward,
} from 'lucide-react'
import { api, availableItems, type Item, type Notify, prettyError, displayDate, sizeText } from './model'
import { Thumb, Modal } from './common'
import { type MatchState, type PhotoSet, type Scope, kindLabel, Pager, safety } from './cleanModel'

export function useMatches(g: number, notify: Notify, album = '', enabled = true) {
  const [snapshot, set] = useState<{ key: string; state: MatchState }>({ key: '', state: {} })
  const status: MatchState = snapshot.key === album ? snapshot.state : {}
  const query = 'clean/match?g=' + g + '&album=' + encodeURIComponent(album)
  const refreshCurrent = useRef<() => Promise<void>>(async () => {})
  const [busy, start] = useState(false)
  const version = useRef(0)
  const current = status.active
  function update(x: MatchState, more = false) {
    set((last) => ({ key: album, state: more || last.key !== album ? x : { ...last.state, ...x } }))
  }
  async function refresh() {
    const seq = ++version.current
    try {
      const state = await api<MatchState>(query + '&full=1')
      if (seq === version.current) update(state, true)
    } catch (e) {
      notify(prettyError(e))
    }
  }
  refreshCurrent.current = refresh
  useEffect(() => {
    if (!enabled) return
    refresh()
    return () => {
      version.current++
    }
  }, [g, album, enabled])
  useEffect(() => {
    if (!current) return
    let pending = false,
      exit = false
    const timer = setInterval(async () => {
      if (pending) return
      const seq = version.current
      pending = true
      try {
        const s = await api<MatchState>(query)
        if (!exit && seq === version.current) {
          if (s.active) update(s)
          else await refresh()
        }
      } catch (e) {
        if (!exit) notify(prettyError(e))
      } finally {
        pending = false
      }
    }, 500)
    return () => {
      exit = true
      clearInterval(timer)
    }
  }, [current, album])
  async function action(body: object) {
    if (busy) return
    start(true)
    try {
      await api('clean/match', { g, album, ...body })
      await refreshCurrent.current()
    } catch (e) {
      notify(prettyError(e))
    } finally {
      start(false)
    }
  }
  return { status, busy, action, refresh, g, album }
}
export type Matches = ReturnType<typeof useMatches>
type Estimate = { eligible: number; cached: number; batch: number }

function useEstimate(session: Matches, scope: Scope) {
  const { g, album, status } = session
  const [value, set] = useState<{ url: string; estimate?: Estimate; failed?: boolean }>()
  const url = 'clean/estimate?g=' + g + '&album=' + encodeURIComponent(album) + '&scope=' + scope
  useEffect(() => {
    if (scope === 'exact' || scope === 'burst' || status.active) return
    let live = true
    api<Estimate>(url)
      .then((estimate) => {
        if (live) set({ url, estimate })
      })
      .catch(() => {
        if (live) set({ url, failed: true })
      })
    return () => {
      live = false
    }
  }, [url, status.active, status.results])
  return value?.url === url ? value : undefined
}

export function Sets({
  scope,
  setScope,
  photos,
  session,
  compare,
  skipped,
  show,
  openExact,
  index,
  goTo,
  sectionRef,
  albumName,
}: {
  scope: Scope
  setScope: (mode: Scope) => void
  photos: Map<string, Item>
  session: Matches
  compare: (group: PhotoSet) => void
  skipped: boolean
  show: (v: boolean) => void
  openExact: () => void
  index: number
  goTo: (index: number) => void
  sectionRef: React.RefObject<HTMLElement | null>
  albumName?: string
}) {
  const { action, status, busy } = session
  const data = status.results?.[scope]
  const sizes = useEstimate(session, scope)
  const stats = sizes?.estimate
  const [askFull, confirm] = useState(false)
  const [showUnread, inspect] = useState(false)
  const [revealError, setRevealError] = useState('')
  const unread = availableItems(data?.unread || [], photos)
  useEffect(() => {
    inspect(false)
    setRevealError('')
  }, [scope, session.album])
  const batch = stats?.batch ?? 120
  const large = !!stats && stats.eligible > batch
  const more = data?.limited && !data.stale
  const next = Math.min(
    batch,
    Math.max(0, (stats?.eligible ?? data?.eligible ?? 0) - (data?.checked || 0))
  )
  const groups = useMemo(
    () =>
      data?.groups
        .map((s) => {
          const ids = s.ids.filter((i) => photos.has(i))
          return { ...s, ids, pick: ids.includes(s.pick) ? s.pick : ids[0] }
        })
        .filter((s) => s.ids.length > 1) ?? [],
    [data, photos]
  )
  const visible = groups.filter((s) => !!s.skip === skipped)
  const count = Math.ceil(visible.length / 24)
  const current = Math.min(index, Math.max(count - 1, 0))
  const pager = <Pager index={current} count={count} set={goTo} />
  const running = !!status.active,
    here = running && !status.foreign && status.scope === scope
  const exact = scope === 'exact'
  const native = scope === 'burst'
  const found = status.results?.exact?.groups.filter((s) => !s.skip).length || 0
  const paused = !status.foreign && status.phase === 'paused' && status.scope === scope
  const statsPending = !exact && !native && !sizes
  function startPrimary() {
    if (paused) return action({ scope, portion: 'resume' })
    if (more && next) return action({ scope, portion: 'next' })
    if (large && data && !data.limited) return confirm(true)
    return action({ scope, portion: 'first' })
  }
  const checkAll = (
    <button className="secondary request-all" disabled={busy} onClick={() => confirm(true)}>
      查找全部
    </button>
  )
  const nskipped = groups.filter((s) => s.skip).length
  const total = status.total || 0,
    scanned = status.done || 0
  const label = exact ? '完全重复' : scope === 'near' ? '相似照片' : '跨时间相似'
  const explain = native
    ? '按相机写入的同一连拍标识分组。'
    : exact
      ? '逐个核对同体积候选的 SHA-256，包括实况短片和关联的 AAE、XMP。'
      : scope === 'near'
        ? '比较一分钟内构图相近的原片，已核实的相同副本归入「完全重复」。'
        : '不限拍摄时间，按构图、明暗和颜色寻找相似画面。已核实的相同副本单独列出。'
  return (
    <section className="clean-inner sets-page">
      {albumName && <div className="scope-note">仅检查相簿「{albumName}」中已载入的照片和实况</div>}
      <div className="clean-row">
        {!exact && !native ? (
          <div className="segdark">
            <button className={scope === 'near' ? 'chosen' : ''} onClick={() => setScope('near')}>
              近拍相似
            </button>
            <button className={scope === 'all' ? 'chosen' : ''} onClick={() => setScope('all')}>
              跨时间相似
            </button>
          </div>
        ) : (
          <h2>{native ? '相机标识分组' : data?.partial ? '相似候选中已核实' : '文件内容校验'}</h2>
        )}
        {data && (nskipped > 0 || skipped) && (
          <button className={'mini' + (skipped ? ' blue' : '')} onClick={() => show(!skipped)}>
            {' '}
            {skipped ? '查看未处理' : '已处理 ' + nskipped}
          </button>
        )}
        <div className="grow" />
        {pager}
        {native ? null : running ? (
          <button className="secondary stop-scan" disabled={busy} onClick={() => action({ op: 'stop' })}>
            <Pause size={16} />
            暂停查找
          </button>
        ) : (
          data && (
            <>
              {!paused && large && data.limited && checkAll}
              <button
                className="open-folder match-run"
                disabled={busy || statsPending}
                onClick={startPrimary}
              >
                <RefreshCw size={16} />
                {paused
                  ? '继续查找'
                  : more && next
                    ? '再查 ' + next + ' 张'
                    : data?.partial
                      ? '查找全部重复项'
                      : data?.stale
                        ? '更新查找'
                        : '重新查找'}
              </button>
            </>
          )
        )}
      </div>
      {(data || running || paused) && (
        <div className="clean-note">
          {data && <strong>{visible.length} 组　</strong>}
          {data?.stale
            ? '有恢复或重新分类的照片尚未检查，请更新查找。'
            : data?.limited
              ? '已查最近 ' +
                data.checked?.toLocaleString() +
                ' / ' +
                data.eligible?.toLocaleString() +
                ' 张，结果仅覆盖已查范围。'
              : data?.partial
                ? '只核对了相似候选。点击「查找全部重复项」可检查' +
                  (albumName ? '当前相簿' : '整个图库') +
                  '。'
                : explain}
          {!native && !exact && found > 0 && (
            <button className="exact-link" onClick={openExact}>
              完全重复 {found} 组 <ArrowRight size={14} />
            </button>
          )}
        </div>
      )}
      {running && !native && (
        <div className="progress-card">
          <div className="match-status">
            <LoaderCircle size={20} className="rotate" />
            <strong>
              {!here
                ? '正在处理其他分类'
                : status.phase === 'hash'
                  ? '正在核对文件内容'
                  : status.phase === 'cluster'
                    ? '正在按画面分组'
                    : '正在分析原片'}
            </strong>
            <span className="grow" />
            {scanned.toLocaleString()} / {total.toLocaleString()}
          </div>
          <progress max={total || 1} value={scanned} />
          <p>
            {status.scope === 'exact'
              ? '只处理大小相同的候选，暂停后下次会重新校验。'
              : '特征只保存在本机。可以切换页面，或暂停后继续。'}
            {status.cached ? ' 已复用 ' + status.cached + ' 项。' : ''}
            {status.phase === 'describe' && ' 低负载模式 · 逐张处理。'}
            {status.elapsed && status.elapsed >= 5 && status.phase === 'describe'
              ? ' 已用 ' +
                Math.floor(status.elapsed / 60) +
                ' 分 ' +
                Math.floor(status.elapsed % 60) +
                ' 秒。'
              : ''}
          </p>
        </div>
      )}
      {paused && !running && data && (
        <div className="clean-note">
          {status.pauseReason || '上次查找已暂停。'}这里保留的是上次完成的结果。
        </div>
      )}
      {status.error && status.scope === scope && <p className="clean-note bad">{status.error}</p>}
      {!!data?.errors && (
        <div className="clean-note unread-note">
          未能读取 {data.errors} 项，已跳过。请检查硬盘连接或文件格式。
          {!!unread.length && (
            <button className="mini" onClick={() => inspect(true)}>
              查看未读项目
            </button>
          )}
          {!data.partial && !running && !paused && (
            <button
              className="mini retry-read"
              disabled={busy}
              onClick={() => action({ scope, portion: 'retry' })}
            >
              {exact ? '重新校验' : '重试本次范围'}
            </button>
          )}
        </div>
      )}
      {showUnread && unread.length > 0 && (
        <Modal caption="未读项目" className="unread-files" close={() => inspect(false)}>
          <p className="fine">
            只列出当前仍在图库中的项目，最多 100 项。可以在原文件夹中核对，查找不会修改原片。
          </p>
          <div className="pref-block">
            {unread.map((item) => (
              <button
                key={item.id}
                className="locate-unread"
                onClick={async () => {
                  setRevealError('')
                  try {
                    await api('reveal', { id: item.id })
                  } catch (e) {
                    setRevealError(prettyError(e))
                  }
                }}
                title={'在文件夹中显示 ' + item.name}
              >
                <span>
                  <strong>{item.name}</strong>
                  <small>{item.folder === '.' ? '当前文件夹' : item.folder}</small>
                </span>
                在文件夹中显示 <ArrowRight size={15} />
              </button>
            ))}
          </div>
          {revealError && (
            <p role="alert" className="bad">
              {revealError}
            </p>
          )}
        </Modal>
      )}
      {!data && native ? (
        <div className="clean-empty">
          <LoaderCircle className="rotate" />
        </div>
      ) : !data ? (
        !running && (
          <div className="clean-empty">
            <div className="empty-mark">{exact ? <CopyCheck /> : <ScanSearch />}</div>
            <h2>{paused ? '查找已暂停' : '查找' + label}</h2>
            <p>{explain}</p>
            {paused && status.pauseReason && <p className="gold">{status.pauseReason}</p>}
            {statsPending && <p>正在核对本机索引…</p>}
            {sizes?.failed && <p>暂时无法统计，先查最近 {batch} 张候选。</p>}
            {stats && (
              <div className="match-estimate">
                <span>
                  <strong>{stats.eligible.toLocaleString()}</strong>候选照片
                </span>
                <span>
                  <strong>{stats.cached.toLocaleString()}</strong>已有特征
                </span>
                <span>
                  <strong>{(stats.eligible - stats.cached).toLocaleString()}</strong>待分析
                </span>
              </div>
            )}
            <p>
              {paused && !exact
                ? '已完成的特征保存在本机，继续时会复用。'
                : exact
                  ? '确认移除前，不会自动移动文件。'
                  : large
                    ? '建议先试一小批。逐张在本机处理，可以边看图边查找，随时暂停。'
                    : '在本机分析，跳过截屏和相机连拍。可随时暂停。'}
            </p>
            <div className="buttons start-analysis">
              <button
                className="primary match-run"
                disabled={busy || statsPending}
                onClick={startPrimary}
              >
                {paused ? '继续查找' : large || sizes?.failed ? '先查最近 ' + batch + ' 张' : '开始查找'}
                <ArrowRight size={18} />
              </button>
              {large && !paused && checkAll}
            </div>
          </div>
        )
      ) : visible.length === 0 ? (
        <div className="clean-empty">
          <CheckCheck />
          <h2>
            {skipped
              ? '没有已处理的分组'
              : data.stale
                ? '图库已更新'
                : data.limited
                  ? '这批没有待选分组'
                  : '当前没有待选分组'}
          </h2>
          <p>
            {data.limited && !data.stale
              ? '其余照片还没有检查，可在上方继续下一批。'
              : data.stale
                ? '点击「更新查找」检查新增照片。'
                : !skipped && nskipped
                  ? '在「已处理」里可以查看跳过和已选留的分组。'
                  : !skipped && scope === 'near'
                    ? '试试跨时间查找，也可以在图库中选择照片并排比较。'
                    : native
                      ? '当前没有同一连拍标识下的多张照片。'
                      : '可以更换文件夹或重新查找。'}
          </p>
        </div>
      ) : (
        <section ref={sectionRef} className="set-scroll" key={scope + skipped + current}>
          <div className="set-grid">
            {visible.slice(current * 24, (current + 1) * 24).map((group) => {
              const all = group.ids.map((i) => photos.get(i)!)
              const first = all[0],
                size = all.reduce((s, a) => s + a.size, 0)
              return (
                <article className="set-card" key={group.id}>
                  <button
                    className="set-link"
                    onClick={() => compare(group)}
                    aria-label={'比较 ' + all.length + ' 张 ' + first.name}
                  >
                    <div className="set-photos">
                      {all.slice(0, 3).map((a, i) => (
                        <div className="set-image" key={a.id}>
                          <Thumb a={a} badges />
                          {i === 2 && all.length > 3 && (
                            <span className="set-plus">+{all.length - 3}</span>
                          )}
                        </div>
                      ))}
                    </div>
                    <div className="set-caption">
                      <strong>
                        {all.length} 张 · {kindLabel[group.kind]}
                        {group.skip && (group.retained ? ' · 已选留' : ' · 已跳过')}
                      </strong>
                      <span>
                        {displayDate(first)}　·　{sizeText(size)}
                        {all.some(safety) ? '　·　含保护项' : ''}
                      </span>
                    </div>
                  </button>
                  <div className="set-options">
                    <button onClick={() => action({ op: 'skip', id: group.id, skip: !group.skip })}>
                      {group.skip ? (
                        <>
                          <RefreshCw size={15} />
                          {group.retained ? '重新挑选' : '撤回跳过'}
                        </>
                      ) : (
                        <>
                          <SkipForward size={15} />
                          跳过
                        </>
                      )}
                    </button>
                    <button className="blue" onClick={() => compare(group)}>
                      挑选保留
                      <ArrowRight size={15} />
                    </button>
                  </div>
                </article>
              )
            })}
          </div>
          {count > 1 && <div className="page-base">{pager}</div>}
        </section>
      )}
      {askFull && (
        <Modal caption="查找全部相似照片？" close={() => confirm(false)} className="analysis-confirm">
          <p>
            将检查{albumName ? '相簿「' + albumName + '」' : '当前图库'}中的{' '}
            {stats?.eligible.toLocaleString()} 张候选，其中约{' '}
            {((stats?.eligible || 0) - (stats?.cached || 0)).toLocaleString()} 张需要读取原片。
          </p>
          <p className="fine">
            外接盘可能会持续忙碌。程序会逐张分析，可随时暂停，内存紧张时会自动暂停。查找不会移动或删除文件。
          </p>
          <div className="custom-buttons">
            <button className="secondary" onClick={() => confirm(false)}>
              取消
            </button>
            <span className="grow" />
            <button
              className="primary confirm-all"
              disabled={busy || !stats}
              onClick={() => {
                confirm(false)
                action({ scope, portion: 'full' })
              }}
            >
              开始全部查找
            </button>
          </div>
        </Modal>
      )}
    </section>
  )
}
