import { useEffect, useState, useRef, useMemo, useLayoutEffect, Suspense, lazy } from 'react'
import {
  ArrowUpDown,
  Search,
  FolderOpen,
  X,
  ChevronLeft,
  Images,
  Layers,
  Ellipsis,
  ListFilter,
  Plus,
  Minus,
  ChevronDown,
  HardDrive,
  SlidersHorizontal,
  Pin,
  PinOff,
  CheckCheck,
  MapPinned,
  CalendarDays,
  ArrowRight,
} from 'lucide-react'
import {
  api,
  availableItems,
  clamp,
  type Item,
  type Status,
  type Notify,
  type Update,
  prettyError,
  fmtDate,
  itemDate,
} from './model'
import { Spinner, Icon } from './common'
import { Collections, Cover, Customize, togglePin, useLayout } from './collections'
import {
  baseList,
  countTypes,
  covers,
  filtered,
  grouped,
  heading,
  isCollection,
  isRoot,
  isShots,
  names,
  page,
  periodLabel,
  type Section,
  type Shelf,
  type View,
} from './browse'
import { DateControls, FilterMenu, Menus } from './menus'
import { Wall, useSelection, SelectionBar } from './wall'
import { Sets } from './matches'
import { RecycleList } from './recovery'
import { usePhotoActions } from './operations'
import { Viewer } from './viewer'
import { ExportPanel } from './sheets'
import { useAlbums, AlbumShelf, AlbumPanel, type Sheet as AlbumSheet } from './albums'
import { AlbumActions, AlbumBar } from './albumBar'
import { SourcePanel, SourceBar } from './sources'
import { previous, usePosition } from './position'
import { usePlaces } from './places'
import './collections.css'
import './albums.css'

const Places = lazy(() => import('./geo/Places'))

type Props = {
  status: Status
  firstPhoto: string
  leaveQuickView: () => void
  items: Item[]
  folder: (op: string, id?: string) => void
  notify: Notify
  issues: Record<string, string>
  update: Update
  reload: () => Promise<void>
  replaceItems: (changed: Item[]) => void
}
type Place = { view: View; offset: number }

export function Gallery({
  status,
  firstPhoto,
  leaveQuickView,
  items,
  folder: requestFolder,
  notify,
  issues,
  update,
  reload,
  replaceItems,
}: Props) {
  const [view, set] = useState<View>(() => (firstPhoto ? page('all') : previous(status)))
  const quick = status.phase !== 'ready'
  const albums = useAlbums(status.generation, notify, !quick)
  const [firstLook, setFirstLook] = useState(!!firstPhoto && !!status.focusId)
  const [sheet, dialog] = useState<AlbumSheet | null>(null)
  const roots = status.sources || []
  const disconnected = roots.filter((s) => issues[s.id] ?? s.issue)
  const reconnected = roots.filter((s) => !s.online && issues[s.id] === '')
  const offline = !!disconnected.length || !!reconnected.length
  const [anchor, markAnchor] = useState('')
  const [offset, markOffset] = useState(0)
  const [menu, setMenu] = useState('')
  const [date, setDate] = useState('')
  const [viewer, show] = useState(firstPhoto)
  const returnToMap = useRef(false)
  const [focus, remember] = useState(firstPhoto || status.spot?.anchor || '')
  const [saving, save] = useState(false)
  const [mode, setMode] = useState<'near' | 'all'>('near')
  const [expanded, expand] = useState<Partial<Record<Section, number>>>({})
  const [practice, tip] = useState(!!status.practice)
  const [cols, setCols] = useState(
    () =>
      status.spot?.columns ??
      (status.demo && !status.practice ? 4 : clamp(Math.round(window.innerWidth / 190), 4, 10))
  )
  const [shotCols, setShotCols] = useState(
    () => status.spot?.shotColumns ?? clamp(Math.round(window.innerWidth / 245), 3, 9)
  )
  const [width, setWidth] = useState(window.innerWidth)
  useEffect(() => {
    const resize = () => setWidth(window.innerWidth)
    window.addEventListener('resize', resize)
    return () => window.removeEventListener('resize', resize)
  }, [])
  const [epoch, bump] = useState(0)
  const top = useRef(0),
    history = useRef<Place[]>(view.source === 'album' ? [{ view: page('collections'), offset: 0 }] : [])
  const section = useRef<HTMLElement>(null),
    input = useRef<HTMLInputElement>(null)
  const prefs = useLayout(notify)
  const home = view.source === 'collections'
  const geographic = view.source === 'map' || view.source === 'trips'
  const geo = usePlaces(status.generation, geographic, notify)
  const directory = view.source === 'albumFolder'
  const adding = view.source === 'addTo'
  const current = albums.byId.get(view.value)
  const album = view.source === 'album' && !view.global ? current : undefined
  const custom =
    album?.order === 'manual' && view.search === null && view.filter === 'all' && view.age === 'all'
  const nameOf = (v: View) =>
    heading(
      v,
      status.label || '当前文件夹',
      v.source === 'root' ? roots.find((s) => s.id === v.value)?.label : albums.byId.get(v.value)?.name
    )
  const inBin = view.source === 'trash'
  const scope = grouped(view)
  const search = view.search !== null
  const sets = !!scope && !search
  const grid = !home && !geographic && !sets && !inBin && !directory && view.shelf === 'all'
  const shots = isShots(view)
  const maxColumns = shots ? clamp(Math.floor(width / 155), 3, 13) : 13
  const columns = shots ? Math.min(maxColumns, shotCols) : cols
  const density = shots ? setShotCols : setCols
  const flush = usePosition(
    status,
    view,
    anchor,
    offset,
    cols,
    shotCols,
    grid && !offline && !status.shallow
  )
  async function folder(op: string, id?: string) {
    await flush()
    requestFolder(op, id)
  }
  const actions = usePhotoActions({
    s: status,
    items,
    notify,
    folder,
    reload: async () => {
      await Promise.all([reload(), albums.refresh(), geo.refresh()])
    },
    inBin,
    needCounts: home,
    within: view.within,
    afterChange: () => choice.close(),
  })
  const { session, map, review, compare } = actions
  const tripAlbum =
    view.source === 'geoPhotos' && !view.global && view.tripId
      ? geo.data?.trips.find((t) => t.id === view.tripId)
      : undefined
  const inTransit = useMemo(() => new Set(tripAlbum?.passages.flatMap((s) => s.ids)), [tripAlbum])
  const part =
    tripAlbum && inTransit.size && inTransit.size !== tripAlbum.ids.length
      ? view.tripPart || 'all'
      : 'all'
  const members = useMemo(() => {
    if (adding) return new Set(current?.ids || [])
    if (!scope || !search) return undefined
    const data = session.status.results?.[scope]
    return new Set(data?.groups.filter((g) => !!g.skip === view.skipped).flatMap((g) => g.ids))
  }, [session.status.results, scope, search, view.skipped, adding, current])
  const base = useMemo(
    () =>
      album
        ? availableItems(album.ids, map)
        : view.source === 'geoPhotos' && !view.global
          ? availableItems(
              (view.geoIds || []).filter((k) => part === 'all' || inTransit.has(k) === (part === 'transit')),
              map
            )
          : baseList(items, view, members),
    [
      items,
      view.source,
      view.value,
      view.rootId,
      view.geoIds,
      view.global,
      members,
      map,
      album,
      part,
      inTransit,
    ]
  )
  const results = useMemo(
    () => (home || sets || inBin || directory ? [] : filtered(base, view)),
    [base, view, home, sets, inBin, directory]
  )
  // Keep the month, age cutoff, active search and album when comparing the two tabs.
  const counts = useMemo(() => {
    if (!shots) return null
    const scoped = filtered(base, {
      ...view,
      source: view.source === 'screens' ? 'all' : view.source,
      filter: view.filter === 'screens' ? 'all' : view.filter,
    })
    return countTypes(scoped)
  }, [base, shots, view])
  const choice = useSelection(results, shots && view.maybe)
  const periods = useMemo(
    () =>
      view.shelf === 'all'
        ? []
        : covers(results, (a) => itemDate(a).slice(0, view.shelf === 'year' ? 4 : 7)),
    [results, view.shelf]
  )
  const title = nameOf(view)
  const photo = viewer ? results.find((a) => a.id === viewer) : null
  const covered = !!photo || actions.comparing
  const blocked = covered || actions.blocked || saving || !!sheet
  const pin =
    !view.within && isCollection(view.source) && !(view.source === 'trips' && view.value)
      ? view.source
      : null
  const fixed = !!pin && prefs.layout.pinned.includes(pin)
  const activeFilter = view.filter !== 'all' || view.age !== 'all'
  const fromHome = home || history.current.some((p) => p.view.source === 'collections')
  const groupCount = scope
    ? session.status.results?.[scope]?.groups.filter((g) => !!g.skip === view.skipped).length
    : undefined
  const summary = geographic
    ? geo.data
      ? view.source === 'map'
        ? geo.data.points.length.toLocaleString() + ' 项有定位'
        : view.value
          ? '按拍摄时间回看'
          : !geo.data.complete && geo.work.active
            ? '等待读取全部位置'
            : geo.data.trips.length.toLocaleString() + ' 段旅程'
      : '本机离线浏览'
    : directory
      ? albums.items.filter((a) => a.parent === view.value).length + ' 个项目'
      : home
        ? items.length.toLocaleString() + ' 个项目'
        : inBin
          ? actions.total === null
            ? '当前文件夹'
            : actions.total.toLocaleString() + ' 个项目'
          : sets
            ? session.status.results?.[scope]?.stale
              ? '有新项目待查找'
              : session.status.results?.[scope]?.limited
                ? '部分结果 · ' + groupCount + ' 组'
                : groupCount === undefined
                  ? '在本机查找'
                  : (view.skipped ? '已处理 ' : '待挑选 ') + groupCount.toLocaleString() + ' 组'
            : tripAlbum && inTransit.size && !search && !activeFilter && part !== 'all'
              ? (part === 'transit' ? '途中 ' : '目的地 ') +
                results.length.toLocaleString() +
                ' / 全程 ' +
                tripAlbum.ids.length.toLocaleString() +
                ' 项'
              : results.length.toLocaleString() + ' 个项目'
  function place(): Place {
    return { view, offset: section.current?.scrollTop ?? top.current }
  }
  function setView(next: View, offset = 0) {
    markAnchor('')
    top.current = offset
    remember('')
    set(next)
    bump((i) => i + 1)
  }
  function visit(next: View, offset = 0) {
    returnToMap.current = false
    choice.close()
    if (next.source === 'addTo') choice.start()
    setMenu('')
    setDate('')
    setView(next, offset)
  }
  function push(next: View) {
    history.current.push(place())
    visit(next)
  }
  function back() {
    const prev = history.current.pop()
    if (prev) visit(prev.view, prev.offset)
    else visit(page('all'))
  }
  function nav(collections: boolean) {
    if (collections && home) return
    if (collections && !fromHome) {
      push(page('collections'))
      return
    }
    const index = history.current.findLastIndex((p) =>
      collections ? p.view.source === 'collections' : p.view.source === 'all' && p.view.search === null
    )
    if (index >= 0) {
      const at = history.current[index]
      history.current.length = index
      visit(at.view, at.offset)
    } else {
      history.current = []
      visit(page(collections ? 'collections' : 'all'))
    }
  }
  function change(patch: Partial<View>) {
    choice.clear()
    setView({ ...view, ...patch })
  }
  function beginSearch() {
    if (geographic) {
      document.querySelector<HTMLInputElement>('.geo-search input')?.focus()
      return
    }
    if (inBin || directory) return
    if (!search) push({ ...(home ? page('all') : view), search: '', shelf: 'all' })
    else input.current?.focus()
  }
  const selectionIds = () => choice.selected.map((a) => a.id)
  function removeMember() {
    if (album && choice.selected.length && choice.selected.length <= 6000)
      dialog({ mode: 'remove', id: album.id, ids: selectionIds() })
  }
  function addPhotos() {
    if (album) push({ ...page('addTo', album.id), search: '' })
  }
  async function finishAdding() {
    if (!current) return
    const n = choice.selected.length
    if (await albums.apply({ op: 'add', id: current.id, ids: selectionIds() })) {
      back()
      notify('已将 ' + n + ' 项加入「' + current.name + '」')
    }
  }
  async function reorder(id: string, target: string) {
    if (!custom || !album || !album.ids.includes(id) || !album.ids.includes(target)) return
    if (await albums.apply({ op: 'reorder', id: album.id, ids: [id], target })) remember(id)
  }
  useEffect(() => {
    if (!albums.ready || albums.error || !view.value || current) return
    if (view.source === 'album' || directory || adding) back()
  }, [albums.ready, albums.error, current, view.source, view.value])
  function peek(a: Item) {
    remember('')
    show(a.id)
  }
  function closeViewer() {
    setFirstLook(false)
    if (quick) {
      leaveQuickView()
      return
    }
    remember(viewer)
    show('')
    if (returnToMap.current) back()
  }
  const changeItem: Update = async (a, patch) => {
    const value = await update(a, patch)
    if ('classification' in patch) await session.refresh()
    if ('accepted' in patch) await geo.refresh()
    return value
  }
  async function favorites(value: boolean) {
    if (saving) return
    save(true)
    try {
      const changed = await api<Item[]>('favorites', {
        g: status.generation,
        ids: choice.selected.map((a) => a.id),
        value,
      })
      replaceItems(changed)
      choice.close()
      notify((value ? '已收藏 ' : '已取消收藏 ') + changed.length + ' 项')
    } catch (e) {
      notify(prettyError(e))
    } finally {
      save(false)
    }
  }
  useLayoutEffect(() => {
    if (section.current) section.current.scrollTop = top.current
  }, [epoch])
  useEffect(() => {
    if (viewer && !photo) show('')
  }, [viewer, photo])
  useEffect(() => {
    if (search) input.current?.focus()
  }, [search])
  useEffect(() => {
    if (blocked || menu) return
    function key(e: KeyboardEvent) {
      if (document.querySelector('.scrim') || e.isComposing) return
      const editing = ['INPUT', 'SELECT', 'TEXTAREA'].includes((e.target as HTMLElement)?.tagName)
      const k = e.key.toLowerCase()
      if (e.ctrlKey && k === 'f' && !inBin) beginSearch()
      else if (e.ctrlKey && !e.shiftKey && k === 'o') folder('pick')
      else if (k === 'f5') folder('refresh')
      else if (k === 'f11') api('fullscreen', {})
      else if (k === 'escape') {
        if (adding) back()
        else if (choice.active) choice.close()
        else if (search || view.period) back()
        else if (activeFilter && grid) change({ filter: 'all', age: 'all', maybe: false })
        else if (view.shelf !== 'all') change({ shelf: 'all' })
        else back()
      } else if (k === 'enter' && e.target === input.current && !choice.active && results.length)
        peek(results[0])
      else if (!editing && choice.active && e.ctrlKey && k === 'a') choice.all()
      else if (!editing && choice.active && k === 'delete' && album) removeMember()
      else if (
        !adding &&
        !editing &&
        choice.active &&
        k === 'delete' &&
        choice.movable.length &&
        choice.selected.length <= 6000
      )
        review(
          'trash',
          choice.movable.map((a) => a.id)
        )
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  const hasParent = history.current.length > 0 || view.source !== 'all' || activeFilter || !!view.period
  const prev = history.current.at(-1)?.view
  const showTime =
    grid &&
    results.length > 0 &&
    !shots &&
    !search &&
    !choice.active &&
    !view.period &&
    (view.source === 'all' || view.source === 'root')
  const recent = session.status
  const pausedTask =
    !recent.active &&
    (recent.phase === 'paused' && recent.scope
      ? {
          album: recent.taskAlbum || '',
          scope: recent.scope,
          done: recent.done || 0,
          total: recent.total || 0,
        }
      : recent.pausedTask)
  const activeScope = pausedTask ? pausedTask.scope : recent.scope
  const openGroup = () =>
    push({
      ...page(activeScope === 'exact' ? 'exact' : 'near'),
      within: (pausedTask ? pausedTask.album : recent.taskAlbum) || undefined,
      mode: activeScope === 'all' ? 'all' : 'near',
    })
  return (
    <>
      <main
        className={'gallery' + (covered ? ' covered' : '') + (home ? ' on-collections' : '')}
        data-phase={status.phase}
        inert={blocked}
      >
        <header className="library-top">
          <div className="title-row">
            {hasParent && !home && (
              <Icon
                title={'返回' + (prev ? nameOf(prev) : '图库')}
                className="round back-page"
                onClick={() => {
                  if (!prev && activeFilter) change({ filter: 'all', age: 'all', maybe: false })
                  else back()
                }}
              >
                <ChevronLeft />
              </Icon>
            )}
            <div className="title-box">
              <h1 title={view.source === 'folder' ? view.value : title}>{title}</h1>
              <div className="summary">
                <span>{summary}</span>
                {grid && date && results.length > 0 && !shots && <span>·　{date}</span>}
              </div>
            </div>
            <button
              className="source"
              onClick={() => setMenu('source')}
              title={roots.map((s) => s.path).join('\n') || status.label}
            >
              <HardDrive size={17} />
              <span>{status.shallow ? '当前文件夹 · ' + status.label : status.label}</span>
              <ChevronDown size={14} />
            </button>
          </div>
          <div className="actions">
            {grid && !choice.active && !search && (
              <div className="zoom-set">
                <Icon
                  title="缩小缩略图"
                  onClick={() => density(columns + 1)}
                  disabled={columns >= maxColumns}
                >
                  <Minus size={17} />
                </Icon>
                <Icon title="放大缩略图" onClick={() => density(columns - 1)} disabled={columns <= 3}>
                  <Plus size={17} />
                </Icon>
              </div>
            )}
            {home && (
              <button
                className="open-folder customize-button"
                disabled={!prefs.ready}
                onClick={() => setMenu('custom')}
              >
                <SlidersHorizontal size={17} />
                自定精选集
              </button>
            )}
            {pin && !search && !choice.active && (
              <Icon
                title={(fixed ? '取消固定' : '固定') + title}
                disabled={!prefs.ready}
                className={'round' + (fixed ? ' pinned' : '')}
                aria-pressed={fixed}
                onClick={() => {
                  prefs.save(togglePin(prefs.layout, pin))
                  notify(fixed ? '已取消固定，照片和集合都会保留' : '已固定到精选集')
                }}
              >
                {fixed ? <PinOff size={18} /> : <Pin size={18} />}
              </Icon>
            )}
            {!choice.active && (
              <button className="open-folder choose-source" onClick={() => folder('pick')}>
                <FolderOpen size={18} />
                打开文件夹
              </button>
            )}
            {grid && (
              <>
                {choice.active && choice.batch.length > 48 && (
                  <button
                    className="text-button select-screen"
                    title="切换当前屏幕内完整可见的项目，跳过待辨认"
                    onClick={() => choice.screen(notify)}
                  >
                    选择本屏
                  </button>
                )}
                {choice.active && !!choice.batch.length && (
                  <button
                    className="text-button select-all"
                    title={
                      choice.batch.length < results.length
                        ? '全选会跳过待辨认的图片'
                        : '选择当前范围内的全部项目'
                    }
                    onClick={choice.all}
                  >
                    {choice.whole
                      ? '取消全选'
                      : choice.batch.length < results.length
                        ? '全选 ' + choice.batch.length + ' 项'
                        : '全选'}
                  </button>
                )}
                {choice.active && !choice.batch.length && !!choice.selected.length && (
                  <button className="text-button" onClick={choice.clear}>
                    清空选择
                  </button>
                )}
                <button
                  className={'open-folder select-mode' + (choice.active ? ' active' : '')}
                  disabled={!results.length && !choice.active}
                  onClick={() => (adding ? back() : choice.active ? choice.close() : choice.start())}
                >
                  {!choice.active && <CheckCheck size={18} />}
                  {choice.active ? '取消' : '选择'}
                </button>
                {!view.global && (
                  <Icon
                    className={'round' + (activeFilter ? ' blue' : '')}
                    title="排序和筛选"
                    onClick={() => setMenu('filter')}
                  >
                    <ListFilter size={21} />
                  </Icon>
                )}
              </>
            )}
            <Icon className="round" title="更多选项" onClick={() => setMenu('more')}>
              <Ellipsis />
            </Icon>
          </div>
        </header>
        {offline && !covered && (
          <div className="availability" role="alert">
            <span>
              {disconnected.length
                ? disconnected.length + ' 个来源未连接或已变化，请接回原盘并刷新。'
                : '来源已重新连接，刷新后可继续浏览。'}
            </span>
            <button onClick={() => setMenu('source')}>管理来源</button>
            <button onClick={() => folder('refresh')}>刷新</button>
          </div>
        )}
        {roots.length > 1 &&
          (((view.source === 'all' || view.source === 'root') && !search && !view.period) || adding) && (
            <SourceBar
              roots={roots}
              issues={issues}
              view={view}
              manage={() => setMenu('source')}
              select={(id) => {
                if (adding) change({ rootId: id })
                else change({ source: id ? 'root' : 'all', value: id })
              }}
            />
          )}
        {tripAlbum && !search && !choice.active && (
          <div className="album-bar trip-album-bar">
            <CalendarDays size={16} />
            <span className="trip-album-dates">
              {tripAlbum.start ? fmtDate(tripAlbum.start) : '拍摄时间未知'}
              {tripAlbum.end !== tripAlbum.start ? ' – ' + fmtDate(tripAlbum.end) : ''}
            </span>
            <span className="grow" />
            {!!inTransit.size && inTransit.size < tripAlbum.ids.length && (
              <div className="segdark trip-parts">
                {(['stays', 'transit', 'all'] as const).map((key) => (
                  <button
                    key={key}
                    data-part={key}
                    className={part === key ? 'chosen' : ''}
                    aria-pressed={part === key}
                    onClick={() => change({ tripPart: key })}
                  >
                    {key === 'stays' ? '目的地' : key === 'transit' ? '途中' : '全部'}{' '}
                    {(key === 'stays'
                      ? tripAlbum.ids.length - inTransit.size
                      : key === 'transit'
                        ? inTransit.size
                        : tripAlbum.ids.length
                    ).toLocaleString()}
                  </button>
                ))}
              </div>
            )}
            <button
              className="mini"
              onClick={() =>
                prev?.source === 'trips' && prev.value === tripAlbum.id
                  ? back()
                  : visit(page('trips', tripAlbum.id))
              }
            >
              <MapPinned size={16} />
              {tripAlbum.route.length} 个停留点 · 行程与整理
            </button>
          </div>
        )}
        {directory && (
          <div className="album-bar folder-bar">
            <AlbumActions dialog={dialog} parent={view.value} />
            <span className="grow" />
            {current && (
              <button
                className="mini album-tools"
                onClick={() => dialog({ mode: 'manage', id: current.id })}
              >
                <Ellipsis size={17} />
                管理文件夹
              </button>
            )}
          </div>
        )}
        {album && (
          <AlbumBar
            album={album}
            store={albums}
            dialog={dialog}
            selecting={choice.active}
            chosen={choice.selected}
            movable={choice.movable}
            review={review}
            notify={notify}
            clear={choice.close}
            find={
              !search && !activeFilter ? (type) => push({ ...page(type), within: album.id }) : undefined
            }
            add={addPhotos}
            reorder={reorder}
            canMove={custom}
          />
        )}
        {pausedTask && !sets && !inBin && !choice.active && !geo.work.active && (
          <div className="practice-banner background-match paused-match">
            <button onClick={openGroup}>
              {pausedTask.album ? '相簿内' : ''}
              {activeScope === 'exact' ? '重复查找' : activeScope === 'all' ? '跨时间相似' : '近拍相似'}
              已暂停
              {pausedTask.total > 0 && (
                <>
                  {' '}
                  · {pausedTask.done.toLocaleString()} / {pausedTask.total.toLocaleString()}
                </>
              )}
              <ArrowRight size={16} />
            </button>
            <button
              className="mini resume-background"
              disabled={session.busy}
              onClick={() =>
                session.action({ album: pausedTask.album, scope: activeScope, portion: 'resume' })
              }
            >
              {activeScope === 'exact' ? '重新校验' : '继续查找'}
            </button>
          </div>
        )}
        {recent.active && !sets && !inBin && (
          <div className="practice-banner background-match">
            <button onClick={openGroup}>
              <Spinner />
              正在查找{recent.scope === 'exact' ? '完全重复' : '相似照片'} ·{' '}
              {(recent.done || 0).toLocaleString()} / {(recent.total || 0).toLocaleString()}　查看进度{' '}
              <ArrowRight size={16} />
            </button>
            <button
              className="mini pause-background"
              disabled={session.busy}
              onClick={() => session.action({ op: 'stop' })}
            >
              暂停查找
            </button>
          </div>
        )}
        {geo.work.active && !geographic && (
          <div className="practice-banner background-match">
            <button onClick={() => push(page('map'))}>
              <Spinner /> 正在读取位置 · {geo.work.done?.toLocaleString()} /{' '}
              {geo.work.total?.toLocaleString()}　查看地图 <ArrowRight size={16} />
            </button>
            <button
              className="mini pause-background"
              disabled={geo.busy || geo.work.stopping}
              onClick={() => geo.run('pause')}
            >
              {geo.work.stopping ? '正在暂停' : '暂停读取'}
            </button>
          </div>
        )}
        {search && (
          <div className="search-row clean-row">
            <div className="searchfield">
              <Search size={19} />
              <input
                ref={input}
                aria-label="搜索"
                placeholder="文件名、日期、文件夹、说明或截屏"
                value={view.search || ''}
                onChange={(e) => change({ search: e.target.value })}
              />
              {view.search && (
                <Icon
                  title="清空搜索词"
                  onClick={() => {
                    change({ search: '' })
                    input.current?.focus()
                  }}
                >
                  <X size={15} />
                </Icon>
              )}
            </div>
            {!isRoot(view) && !adding && (
              <div className="segdark search-range">
                <button
                  className={!view.global ? 'chosen' : ''}
                  onClick={() => change({ global: false })}
                >
                  当前范围
                </button>
                <button className={view.global ? 'chosen' : ''} onClick={() => change({ global: true })}>
                  全部图库
                </button>
              </div>
            )}
            {!adding && (
              <button className="text-button" title="结束搜索" onClick={back}>
                取消搜索
              </button>
            )}
          </div>
        )}
        {grid && shots && counts && (
          <div className="clean-row shot-controls">
            <div className="segdark">
              <button className={!view.maybe ? 'chosen' : ''} onClick={() => change({ maybe: false })}>
                截屏 {counts.screens}
              </button>
              <button className={view.maybe ? 'chosen' : ''} onClick={() => change({ maybe: true })}>
                待辨认 {counts.maybe}
              </button>
            </div>
            <DateControls v={view} change={change} />
            {!album && (
              <button className="mini" onClick={() => change({ ascending: !view.ascending })}>
                <ArrowUpDown size={15} />
                {view.ascending ? '最早在前' : '最新在前'}
              </button>
            )}
            <span className="grow" />
            <small>
              {view.maybe
                ? '逐张确认，可在大图中更正分类'
                : choice.active
                  ? 'Shift 连选 · 放大核对后按空格勾选'
                  : '点开查看，选择后可比较或移除'}
            </small>
          </div>
        )}
        {grid &&
          !view.global &&
          activeFilter &&
          (!shots || (view.filter !== 'all' && view.filter !== 'screens')) && (
            <div className="filters-applied">
              {view.filter !== 'all' && (
                <button className="mini" onClick={() => change({ filter: 'all', maybe: false })}>
                  {names[view.filter]}
                  <X size={14} />
                </button>
              )}
              {view.age !== 'all' && !shots && (
                <button className="mini" onClick={() => change({ age: 'all' })}>
                  {view.age === 'date' ? view.date + ' 之前' : view.age + ' 天前'}
                  <X size={14} />
                </button>
              )}
            </div>
          )}
        {home ? (
          <Collections
            items={items}
            root={status.label!}
            practice={practice}
            open={push}
            prefs={prefs}
            customize={() => setMenu('custom')}
            status={session.status}
            bin={actions.total}
            mode={mode}
            expanded={expanded}
            expand={(k, index) => expand((v) => ({ ...v, [k]: index }))}
            hideTip={() => tip(false)}
            sectionRef={section}
            albumActions={
              <AlbumActions
                dialog={dialog}
                all={albums.items.length ? () => push(page('albumFolder')) : undefined}
              />
            }
            albumShelf={<AlbumShelf store={albums} photos={map} compact open={push} dialog={dialog} />}
          />
        ) : geographic ? (
          <Suspense
            fallback={
              <div className="no-result">
                <Spinner label="正在打开离线地图" />
              </div>
            }
          >
            <Places
              view={view}
              previous={prev}
              geo={geo}
              albums={albums}
              photos={map}
              notify={notify}
              open={push}
              replace={visit}
              back={back}
              gallery={(label, ids, first, chronological = false, tripId, tripPart) => {
                // Use the exact trip order, including ties and undated members.
                // filtered() reverses the descending base when ascending is true.
                push({
                  ...page('geoPhotos', label),
                  tripId,
                  tripPart,
                  geoIds: chronological ? ids.slice().reverse() : ids,
                  ascending: chronological,
                })
                if (first) {
                  returnToMap.current = true
                  show(first)
                }
              }}
            />
          </Suspense>
        ) : directory ? (
          <section className="album-page scroll-page" ref={section}>
            <AlbumShelf
              store={albums}
              photos={map}
              parent={view.value}
              open={push}
              dialog={dialog}
              number={view.groupPage}
              goTo={(groupPage) => change({ groupPage })}
            />
          </section>
        ) : inBin ? (
          actions.binError ? (
            <div className="no-result">
              <p>{actions.binError}</p>
              <button className="secondary" onClick={actions.retry}>
                重新读取
              </button>
            </div>
          ) : actions.removed ? (
            <RecycleList items={actions.removed} review={review} g={status.generation} />
          ) : (
            <div className="no-result">
              <Spinner label="正在读取回收记录" />
            </div>
          )
        ) : sets && scope ? (
          <Sets
            scope={scope}
            session={session}
            photos={map}
            compare={compare}
            skipped={view.skipped}
            show={(skipped) => change({ skipped, groupPage: 0 })}
            sectionRef={section}
            index={view.groupPage}
            goTo={(groupPage) => change({ groupPage })}
            setScope={(v) => {
              if (v === 'near' || v === 'all') {
                setMode(v)
                change({ mode: v, skipped: false, groupPage: 0 })
              }
            }}
            albumName={view.within ? albums.byId.get(view.within)?.name : undefined}
            openExact={() => push({ ...page('exact'), within: view.within })}
          />
        ) : (view.source === 'album' || adding) && !albums.ready ? (
          <div className="no-result">
            <Spinner label="正在读取相簿" />
          </div>
        ) : album && !results.length && !search && !activeFilter ? (
          <div className="no-result empty-album">
            <Images size={39} />
            <h2>
              {album.missing
                ? '部分照片未载入'
                : album.trashed
                  ? '这里的照片已移入最近删除'
                  : '相簿还没有照片'}
            </h2>
            <p>
              {album.missing
                ? '打开对应的照片来源后，原有成员会重新显示。'
                : album.trashed
                  ? '恢复原件后会重新出现在相簿里。'
                  : '可以从图库添加照片、实况和视频，原片保留在原处。'}
            </p>
            <button className="primary" onClick={addPhotos}>
              <Plus size={18} />
              添加照片或视频
            </button>
            {!!album.missing && (
              <button className="text-button" onClick={() => setMenu('source')}>
                管理来源
              </button>
            )}
            {!!album.trashed && (
              <button className="text-button" onClick={() => push(page('trash'))}>
                查看最近删除
              </button>
            )}
          </div>
        ) : adding && !results.length ? (
          <div className="no-result">
            <Images size={38} />
            <h2>{view.search || activeFilter ? '没有符合条件的项目' : '当前范围没有可添加的新项目'}</h2>
            <p>已在相簿里的项目不会重复出现。</p>
            <button className="secondary" onClick={back}>
              返回相簿
            </button>
          </div>
        ) : !results.length ? (
          <div className="no-result">
            {items.length === 0 && isRoot(view) && !search ? (
              <>
                <Images size={38} />
                <h2>
                  {offline
                    ? '未载入照片来源'
                    : roots.length > 1
                      ? '这些来源中没有照片或视频'
                      : '这个文件夹里没有照片或视频'}
                </h2>
                {offline && <p>接回原盘后点击刷新。如果盘符改变，可在管理来源中重新定位。</p>}
                <button
                  className="secondary to-bin"
                  onClick={() => {
                    history.current.push(place(), { view: page('collections'), offset: 0 })
                    visit(page('trash'))
                  }}
                >
                  查看最近删除
                </button>
                <button className="text-button" onClick={() => folder('pick')}>
                  选择其他文件夹
                </button>
              </>
            ) : (
              <>
                <Search size={36} />
                <h2>
                  {shots && view.maybe
                    ? '没有符合条件的待辨认图片'
                    : shots
                      ? '没有符合条件的截屏'
                      : '没有符合条件的项目'}
                </h2>
                {shots && (
                  <p>
                    {view.age === 'date' && !view.date
                      ? '请先选择截止日期。'
                      : '可在图库打开静态照片，点「信息」更正截屏分类。'}
                  </p>
                )}
                {search && !isRoot(view) && !view.global ? (
                  <button className="secondary" onClick={() => change({ global: true })}>
                    在全部图库中搜索
                  </button>
                ) : activeFilter && !view.global ? (
                  <button
                    className="secondary"
                    onClick={() => change({ filter: 'all', age: 'all', maybe: false })}
                  >
                    清除筛选
                  </button>
                ) : (
                  <button className="secondary" onClick={back}>
                    {search ? '结束搜索' : '返回上一级'}
                  </button>
                )}
              </>
            )}
          </div>
        ) : grid && photo && firstLook ? null : grid ? (
          <Wall
            key={epoch}
            items={results}
            open={peek}
            cols={columns}
            shots={shots}
            choice={choice}
            onDate={(text, id, dy) => {
              setDate(text)
              markAnchor(id)
              markOffset(dy)
            }}
            offset={!epoch && status.spot ? (status.spot.offset ?? 0) : undefined}
            initial={top.current}
            saveTop={(y) => (top.current = y)}
            focus={focus}
            move={custom && !choice.active ? reorder : undefined}
          />
        ) : (
          <section className="periods scroll-page" ref={section}>
            <div className="period-grid">
              {periods.map(([k, g]) => (
                <Cover
                  key={k}
                  image={g.image}
                  title={periodLabel(k)}
                  sub={g.count.toLocaleString() + ' 项'}
                  onClick={() => push({ ...view, shelf: 'all', period: k })}
                />
              ))}
            </div>
          </section>
        )}
        {adding ? (
          <footer className="clean-actions adding-bar">
            <div>
              <strong>已选 {choice.selected.length} 项</strong>
              <small>
                {choice.selected.length > 6000
                  ? '每批最多加入 6,000 项'
                  : '已在相簿里的照片不会重复显示'}
              </small>
            </div>
            <span className="grow" />
            <button className="secondary" onClick={back}>
              取消
            </button>
            <button
              className="primary add-confirm"
              disabled={albums.busy || !choice.selected.length || choice.selected.length > 6000}
              onClick={finishAdding}
            >
              加入相簿
            </button>
          </footer>
        ) : choice.active ? (
          <SelectionBar
            choice={choice}
            review={review}
            compare={compare}
            favorite={favorites}
            exportOne={() => setMenu('export')}
            addAlbum={() => dialog({ mode: 'choose', ids: selectionIds() })}
            removeMember={album ? removeMember : undefined}
          />
        ) : (
          !inBin && (
            <footer className="gallery-bottom">
              <div className="glass nav-group">
                <button className={!fromHome ? 'selected' : ''} onClick={() => nav(false)}>
                  <Images />
                  图库
                </button>
                <button className={fromHome ? 'selected' : ''} onClick={() => nav(true)}>
                  <Layers />
                  精选集
                </button>
              </div>
              {(showTime || view.shelf !== 'all') && (
                <div className="glass segments">
                  {(['year', 'month', 'all'] as Shelf[]).map((k, i) => (
                    <button
                      key={k}
                      className={view.shelf === k ? 'active' : ''}
                      onClick={() => change({ shelf: k })}
                    >
                      {['年', '月', '全部'][i]}
                    </button>
                  ))}
                </div>
              )}
              {!search && !directory && !geographic && (
                <Icon title="搜索  Ctrl+F" className="search-btn glass" onClick={beginSearch}>
                  <Search size={23} />
                </Icon>
              )}
            </footer>
          )
        )}
        <Menus menu={menu} setMenu={setMenu} status={status} folder={folder} notify={notify} />
        {menu === 'source' && (
          <SourcePanel
            status={status}
            issues={issues}
            folder={folder}
            close={() => setMenu('')}
            open={(v) => push(v)}
          />
        )}
        {menu === 'filter' && (
          <FilterMenu v={view} base={base} change={change} close={() => setMenu('')} />
        )}
        {menu === 'custom' && (
          <Customize
            layout={prefs.layout}
            save={prefs.save}
            close={() => setMenu('')}
            burst={!!session.status.results?.burst?.groups.length}
          />
        )}
        {menu === 'export' && choice.selected.length === 1 && (
          <ExportPanel
            item={choice.selected[0]}
            close={() => setMenu('')}
            update={changeItem}
            notify={notify}
          />
        )}
      </main>
      {photo && (
        <Viewer
          key={photo.id}
          item={photo}
          items={results}
          navigate={(a) => {
            setFirstLook(false)
            show(a.id)
          }}
          update={changeItem}
          notify={notify}
          origin={status.showcase && firstLook ? '体验图库' : title}
          back={closeViewer}
          shots={shots}
          preview={quick && !!status.quickReadOnly}
          reading={quick}
          playOnce={firstLook && photo.kind === 'live' && ['id', 'package'].includes(photo.status)}
          showcase={firstLook && status.showcase}
          addAlbum={!adding && !quick ? () => dialog({ mode: 'choose', ids: [photo.id] }) : undefined}
          selection={
            choice.active
              ? { selected: choice.ids.has(photo.id), toggle: () => choice.toggle(photo) }
              : undefined
          }
        />
      )}
      {!photo && !menu && !sheet && actions.overlay}
      {sheet && (
        <AlbumPanel
          sheet={sheet}
          store={albums}
          photos={map}
          close={() => dialog(null)}
          done={(cmd, node) => {
            dialog(null)
            if (cmd.op === 'delete') {
              if (cmd.id === view.value) back()
              notify(
                albums.byId.get(cmd.id || '')?.kind === 'folder'
                  ? '已解散文件夹，里面的相簿已移到上一级'
                  : '已删除相簿，原片保留在原处'
              )
            } else if (cmd.op === 'remove') {
              choice.close()
              notify('已从相簿移除 ' + cmd.ids!.length + ' 项，原件保留在图库中')
            } else if (node && (cmd.op === 'add' || cmd.ids?.length)) {
              if (!photo) choice.close()
              notify('已加入「' + node.name + '」')
            } else if (cmd.op === 'create' && node) {
              push(page(node.kind === 'folder' ? 'albumFolder' : 'album', node.id))
            } else notify('相簿已更新')
          }}
        />
      )}
      {saving && (
        <div className="scrim">
          <Spinner label="正在更新收藏" />
        </div>
      )}
    </>
  )
}
