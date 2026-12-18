import {
  ArrowLeft,
  ArrowRight,
  Ellipsis,
  FolderPlus,
  Image as ImageIcon,
  Plus,
  Trash2,
  CopyCheck,
  ScanSearch,
} from 'lucide-react'
import { Icon } from './common'
import type { Album, Sheet, AlbumStore } from './albums'
import type { Item, Notify } from './model'
import type { Review } from './cleanModel'

export function AlbumBar({
  album,
  store,
  dialog,
  selecting,
  chosen,
  movable,
  review,
  notify,
  clear,
  add,
  reorder,
  canMove,
  find,
}: {
  album: Album
  store: AlbumStore
  dialog: (d: Sheet) => void
  selecting: boolean
  chosen: Item[]
  movable: Item[]
  review: Review
  notify: Notify
  clear: () => void
  add: () => void
  reorder: (id: string, target: string) => void
  canMove: boolean
  find?: (type: 'near' | 'exact') => void
}) {
  const key = chosen.length === 1 ? chosen[0].id : ''
  const index = album.ids.indexOf(key)
  const order = album.order
  const status = [
    album.missing ? album.missing + ' 项在其他来源或暂不可用' : '',
    album.trashed ? album.trashed + ' 项在最近删除' : '',
  ]
    .filter(Boolean)
    .join(' · ')
  return (
    <div className="album-bar">
      {selecting ? (
        <>
          <button
            className="mini album-cover"
            disabled={!key || store.busy}
            onClick={async () => {
              if (await store.apply({ op: 'cover', id: album.id, ids: [key] })) {
                notify('已更新「' + album.name + '」的封面')
                clear()
              }
            }}
          >
            <ImageIcon size={15} />
            设为封面
          </button>
          {canMove && (
            <>
              <Icon
                title="前移一位"
                disabled={index <= 0}
                onClick={() => reorder(key, album.ids[index - 1])}
              >
                <ArrowLeft size={16} />
              </Icon>
              <Icon
                title="后移一位"
                disabled={index < 0 || index >= album.ids.length - 1}
                onClick={() => reorder(key, album.ids[index + 1])}
              >
                <ArrowRight size={16} />
              </Icon>
            </>
          )}
          <span className="album-message">从相簿移除只解除关联，硬盘原件保留。</span>
          <div className="grow" />
          <button
            className="mini red trash-members"
            disabled={!movable.length || chosen.length > 6000}
            onClick={() =>
              review(
                'trash',
                movable.map((a) => a.id)
              )
            }
          >
            <Trash2 size={15} />
            核对移入最近删除{movable.length ? ' · ' + movable.length : ''}
          </button>
        </>
      ) : (
        <>
          <button className="mini blue add-members" onClick={add}>
            <Plus size={16} />
            添加照片或视频
          </button>
          <select
            aria-label="相簿排列顺序"
            disabled={store.busy}
            value={order}
            onChange={async (e) => {
              await store.apply({ op: 'sort', id: album.id, order: e.target.value })
            }}
          >
            <option value="recent">最新在前</option>
            <option value="oldest">最早在前</option>
            <option value="manual">自定顺序</option>
          </select>
          {find && album.ids.length > 1 && (
            <>
              <button className="mini album-near" onClick={() => find('near')}>
                <ScanSearch size={15} />
                查找相似
              </button>
              <button className="mini album-exact" onClick={() => find('exact')}>
                <CopyCheck size={15} />
                查找重复
              </button>
            </>
          )}
          <small className="album-message" title={status}>
            {status || (canMove ? '拖动照片调整顺序，或选中一项前移、后移' : '')}
          </small>
          <div className="grow" />
          <button className="mini album-tools" onClick={() => dialog({ mode: 'manage', id: album.id })}>
            <Ellipsis size={17} />
            管理相簿
          </button>
        </>
      )}
    </div>
  )
}
export function AlbumActions({
  dialog,
  parent = '',
  all,
}: {
  dialog: (v: Sheet) => void
  parent?: string
  all?: () => void
}) {
  return (
    <div className="album-actions">
      {all && (
        <button className="text-button album-all" onClick={all}>
          查看全部
        </button>
      )}
      <Icon
        title="新建相簿文件夹"
        className="create-folder"
        onClick={() => dialog({ mode: 'newFolder', parent })}
      >
        <FolderPlus size={18} />
      </Icon>
      <Icon title="新建相簿" className="create-album" onClick={() => dialog({ mode: 'new', parent })}>
        <Plus size={19} />
      </Icon>
    </div>
  )
}
