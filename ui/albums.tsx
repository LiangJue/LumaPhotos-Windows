import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Album as AlbumIcon,
  Ellipsis,
  Folder,
  FolderInput,
  FolderPlus,
  Pencil,
  Plus,
  Trash2,
  CirclePlus,
} from 'lucide-react'
import { api, prettyError, type Item, type Notify } from './model'
import { Icon, Modal, Row, Spinner, Thumb } from './common'
import { page, type View } from './browse'
import { Pager } from './cleanModel'

export type Album = {
  id: string
  kind: 'folder' | 'album'
  name: string
  parent: string
  cover: string
  order: 'recent' | 'oldest' | 'manual'
  ids: string[]
  missing: number
  trashed: number
}
type Snapshot = { revision: number; albums: Album[]; changed?: string }
type Command = {
  op: string
  trip?: string
  tripRevision?: number
  includeTransit?: boolean
  id?: string
  name?: string
  parent?: string
  kind?: string
  order?: string
  ids?: string[]
  target?: string
}
export type Sheet = {
  mode: 'choose' | 'new' | 'newFolder' | 'manage' | 'remove' | 'rename' | 'delete' | 'move'
  parent?: string
  id?: string
  ids?: string[]
}

export function useAlbums(g: number, notify: Notify, enabled = true) {
  const [state, set] = useState<Snapshot>({ revision: 0, albums: [] })
  const [ready, loaded] = useState(false)
  const [busy, working] = useState(false)
  const [error, fail] = useState('')
  const pending = useRef(false)
  const version = useRef(0)
  const refresh = useCallback(async () => {
    const seq = ++version.current
    try {
      const data = await api<Snapshot>('albums?g=' + g)
      if (seq === version.current) {
        set(data)
        fail('')
      }
    } catch (e) {
      if (seq === version.current) fail(prettyError(e))
    } finally {
      if (seq === version.current) loaded(true)
    }
  }, [g])
  useEffect(() => {
    if (!enabled) return
    refresh()
    return () => {
      version.current++
    }
  }, [refresh, enabled])
  const byId = useMemo(() => new Map(state.albums.map((a) => [a.id, a])), [state.albums])
  async function apply(command: Command) {
    if (!ready || pending.current) return
    pending.current = true
    working(true)
    ++version.current
    try {
      const data = await api<Snapshot>('albums', { ...command, g, revision: state.revision })
      set(data)
      fail('')
      return data
    } catch (e) {
      const message = prettyError(e)
      notify(message)
      if (message.includes('刚刚发生')) await refresh()
    } finally {
      working(false)
      pending.current = false
    }
  }
  return { items: state.albums, byId, busy, ready, error, refresh, apply }
}
export type AlbumStore = ReturnType<typeof useAlbums>
function albumPath(a: Album, map: Map<string, Album>) {
  const parts = [a.name]
  let parent = map.get(a.parent)
  while (parent && parts.length <= map.size) {
    parts.unshift(parent.name)
    parent = map.get(parent.parent)
  }
  return parts.join(' / ')
}
function inside(a: Album, folder: string, map: Map<string, Album>) {
  let p: Album | undefined = a
  while (p) {
    if (p.id === folder) return true
    p = map.get(p.parent)
  }
  return false
}
function AlbumArt({
  album,
  photos,
  children,
}: {
  album: Album
  photos: Map<string, Item>
  children: Album[]
}) {
  const isFolder = album.kind === 'folder'
  const cover = photos.get(album.cover)
  const covers = children
    .map((n) => photos.get(n.cover))
    .filter((a): a is Item => !!a)
    .slice(0, 4)
  if (!isFolder && cover) return <Thumb a={cover} key={cover.id} />
  if (isFolder && covers.length)
    return (
      <span className="folder-art">
        {covers.map((image, i) => (
          <span key={i}>
            <Thumb key={image.id} a={image} />
          </span>
        ))}
      </span>
    )
  return <span className="album-blank">{isFolder ? <Folder /> : <AlbumIcon />}</span>
}
export function AlbumShelf({
  store,
  photos,
  parent = '',
  compact = false,
  open,
  dialog,
  number = 0,
  goTo,
}: {
  store: AlbumStore
  photos: Map<string, Item>
  parent?: string
  compact?: boolean
  open: (v: View) => void
  dialog: (s: Sheet) => void
  number?: number
  goTo?: (page: number) => void
}) {
  if (!store.ready) return <Spinner label="正在读取相簿" />
  if (store.error)
    return (
      <button className="text-button" onClick={store.refresh}>
        读取相簿失败，点此重试
      </button>
    )
  const list = store.items.filter((a) => a.parent === parent)
  if (!list.length)
    return (
      <div className={'empty-albums' + (compact ? ' compact' : '')}>
        {!compact && <AlbumIcon size={44} />}
        <div>
          <strong>{compact ? '创建第一本相簿' : '这里还没有相簿'}</strong>
          <small>把不同年份的照片放在一起，原片保留在原目录。</small>
        </div>
        <div className="buttons">
          <button className="mini new-album" onClick={() => dialog({ mode: 'new', parent })}>
            <Plus size={16} />
            新建相簿
          </button>
          <button
            className="mini new-album-folder"
            onClick={() => dialog({ mode: 'newFolder', parent })}
          >
            <FolderPlus size={16} />
            新建文件夹
          </button>
        </div>
      </div>
    )
  const count = Math.ceil(list.length / 30),
    index = Math.min(number, count - 1)
  return (
    <>
      <div className={'album-grid' + (compact ? ' compact' : '')}>
        {list.slice(compact ? 0 : 30 * index, compact ? 5 : 30 * (index + 1)).map((a) => {
          const children = store.items.filter((n) => n.parent === a.id)
          const isFolder = a.kind === 'folder'
          const available = a.ids.filter((id) => photos.has(id)).length
          return (
            <article
              className={'album-card' + (isFolder ? ' is-folder' : '')}
              data-album-id={a.id}
              key={a.id}
            >
              <button
                className="album-link"
                onClick={() => open(page(isFolder ? 'albumFolder' : 'album', a.id))}
                title={a.name}
              >
                <span className="album-art">
                  <AlbumArt album={a} photos={photos} children={children} />
                </span>
                <span className="album-caption">
                  <strong>
                    {isFolder && <Folder size={16} />}
                    {a.name}
                  </strong>
                  <small>
                    {isFolder
                      ? children.length + ' 个项目'
                      : available.toLocaleString() +
                        ' 项' +
                        (a.missing ? ' · ' + a.missing + ' 项未载入' : '')}
                  </small>
                </span>
              </button>
              <Icon
                title={'管理' + a.name}
                className="album-ellipsis"
                onClick={() => dialog({ mode: 'manage', id: a.id })}
              >
                <Ellipsis size={18} />
              </Icon>
            </article>
          )
        })}
      </div>
      {!compact && goTo && count > 1 && (
        <div className="page-base">
          <Pager index={index} count={count} set={goTo} />
        </div>
      )}
    </>
  )
}

export function AlbumPanel({
  sheet,
  store,
  photos,
  close,
  done,
}: {
  sheet: Sheet
  store: AlbumStore
  photos: Map<string, Item>
  close: () => void
  done: (cmd: Command, node?: Album) => void
}) {
  const current = store.byId.get(sheet.id || '')
  const [mode, setMode] = useState(sheet.mode)
  const [name, setName] = useState(current?.name || '')
  const [parent, setParent] = useState(sheet.parent ?? current?.parent ?? '')
  const [find, search] = useState('')
  const [hint, warning] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const fixed = mode === 'rename' || mode === 'move'
  const folder = mode === 'newFolder' || !!(current?.kind === 'folder' && mode !== 'new')
  const noun = folder ? '文件夹' : '相簿'
  const isNew = mode === 'new' || mode === 'newFolder'
  const selected = sheet.ids || []
  const caption =
    mode === 'choose'
      ? '加入相簿'
      : mode === 'manage'
        ? '管理' + noun
        : mode === 'delete'
          ? folder
            ? '解散文件夹？'
            : '删除相簿？'
          : mode === 'remove'
            ? '从相簿移除？'
            : mode === 'move'
              ? '移到文件夹'
              : mode === 'rename'
                ? '重命名' + noun
                : selected.length
                  ? '新建并加入相簿'
                  : '新建' + noun
  const paths = store.items.filter(
    (a) => a.kind === 'folder' && (!current || !inside(a, current.id, store.byId))
  )
  const options = store.items.filter(
    (a) =>
      a.kind === 'album' && albumPath(a, store.byId).toLowerCase().includes(find.trim().toLowerCase())
  )
  useEffect(() => {
    if (isNew || mode === 'rename') {
      input.current?.focus()
      input.current?.select()
    }
  }, [mode])
  async function submit(cmd: Command) {
    warning('')
    const result = await store.apply(cmd)
    if (result)
      done(
        cmd,
        result.albums.find((n) => n.id === result.changed)
      )
  }
  function formSubmit() {
    if (mode === 'move') return submit({ op: 'move', id: current!.id, parent })
    if (!name.trim()) {
      warning('请输入' + noun + '名称')
      input.current?.focus()
      return
    }
    if (mode === 'rename') return submit({ op: 'rename', id: current!.id, name })
    return submit({ op: 'create', kind: folder ? 'folder' : 'album', name, parent, ids: selected })
  }
  return (
    <Modal
      caption={caption}
      close={() => {
        if (!store.busy) close()
      }}
      className="album-panel"
    >
      {mode === 'choose' ? (
        <>
          <p className="fine">已选 {selected.length} 项。重复加入同一本相簿只保留一份。</p>
          <button className="new-from-selection" onClick={() => setMode('new')}>
            <CirclePlus size={21} />
            新建相簿
          </button>
          {store.items.filter((a) => a.kind === 'album').length > 5 && (
            <input
              className="album-input"
              placeholder="查找相簿或文件夹"
              value={find}
              onChange={(e) => search(e.target.value)}
            />
          )}
          <div className="pref-block destination-list">
            {options.map((a) => {
              const keys = new Set(a.ids)
              const n = selected.filter((k) => !keys.has(k)).length
              return (
                <button
                  className="album-destination"
                  disabled={!n || store.busy}
                  key={a.id}
                  onClick={() => submit({ op: 'add', id: a.id, ids: selected })}
                >
                  <span className="destination-art">
                    <AlbumArt album={a} children={[]} photos={photos} />
                  </span>
                  <span>
                    <strong>{a.name}</strong>
                    <small>
                      {a.parent ? albumPath(a, store.byId) + ' · ' : ''}
                      {a.ids.length} 项
                    </small>
                  </span>
                  <small>{n ? '添加 ' + n + ' 项' : '已在相簿中'}</small>
                </button>
              )
            })}
          </div>
          {!!find && !options.length && <p>没有找到相簿。</p>}
        </>
      ) : mode === 'manage' && current ? (
        <>
          <div className="album-panel-head">
            <span className="destination-art">
              <AlbumArt
                album={current}
                photos={photos}
                children={store.items.filter((n) => n.parent === current.id)}
              />
            </span>
            <strong>{albumPath(current, store.byId)}</strong>
          </div>
          <div className="pref-block">
            <Row icon={<Pencil />} label="重命名" onClick={() => setMode('rename')} />
            <Row icon={<FolderInput />} label="移到文件夹" onClick={() => setMode('move')} />
            <Row
              icon={<Trash2 className="red" />}
              label={folder ? '解散文件夹' : '删除相簿'}
              onClick={() => setMode('delete')}
            />
          </div>
        </>
      ) : (mode === 'remove' || mode === 'delete') && current ? (
        <>
          <p className="album-warning">
            {mode === 'remove'
              ? '将 ' + selected.length + ' 个项目从「' + current.name + '」移除。'
              : folder
                ? '解散「' + current.name + '」后，里面的相簿和子文件夹会移到上一级。'
                : '删除「' + current.name + '」及其成员关系，包括未载入的项目。相簿本身无法恢复。'}
          </p>
          <p className="fine">
            图库中的照片、实况短片、已有编辑和其他相簿里的照片都会保留。硬盘文件不会移动。
          </p>
          <div className="custom-buttons">
            <button className="secondary" onClick={close}>
              取消
            </button>
            <span className="grow" />
            <button
              disabled={store.busy}
              className="secondary red album-confirm"
              onClick={() => submit({ op: mode, id: current.id, ids: selected })}
            >
              {mode === 'remove' ? '仅从相簿移除' : folder ? '解散文件夹' : '删除相簿'}
            </button>
          </div>
        </>
      ) : isNew || fixed ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            formSubmit()
          }}
        >
          {mode !== 'move' && (
            <label className="album-field">
              {noun}名称
              <input
                className="album-input"
                ref={input}
                value={name}
                maxLength={80}
                onChange={(e) => setName(e.target.value)}
                placeholder={folder ? '例如  旅行' : '例如  加拿大的冬天'}
                autoComplete="off"
              />
            </label>
          )}
          {mode !== 'rename' && (
            <label className="album-field">
              所在位置
              <select value={parent} onChange={(e) => setParent(e.target.value)}>
                <option value="">我的相簿</option>
                {paths.map((n) => (
                  <option key={n.id} value={n.id}>
                    {albumPath(n, store.byId)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {hint && <p className="bad">{hint}</p>}
          <p className="fine">
            {folder
              ? '这个文件夹用于归类相簿，硬盘目录保持原样。'
              : selected.length
                ? '将加入 ' + selected.length + ' 项，原片不会复制或移动。'
                : '一张照片可以同时放入多本相簿，不额外复制原件。'}
          </p>
          <div className="custom-buttons">
            <button type="button" className="secondary" onClick={close}>
              取消
            </button>
            <span className="grow" />
            <button className="primary album-submit" disabled={store.busy} type="submit">
              {isNew ? '创建' : '完成'}
            </button>
          </div>
        </form>
      ) : (
        <p>此相簿已变更，请重新打开。</p>
      )}
    </Modal>
  )
}
