import { useState } from 'react'
import {
  ChevronLeft,
  Folder,
  FolderOpen,
  FolderPlus,
  HardDrive,
  History,
  ListChecks,
  RefreshCw,
  Unplug,
  MinusCircle,
} from 'lucide-react'
import { Icon, Live, Modal, Row } from './common'
import type { Status, PhotoSource } from './model'
import { page, type View } from './browse'

type Props = {
  status: Status
  issues: Record<string, string>
  folder: (op: string, id?: string) => void
  close: () => void
  open: (v: View) => void
}
export function SourcePanel({ status, issues, folder, close, open }: Props) {
  const [drop, ask] = useState<PhotoSource>()
  const roots = status.sources || []
  function run(op: string, id?: string) {
    close()
    folder(op, id)
  }
  if (drop)
    return (
      <Modal
        caption={roots.length > 1 ? '移除这个来源？' : '关闭并移除这个来源？'}
        className="source-drop"
        close={() => ask(undefined)}
      >
        <p className="fileloc">{drop.path}</p>
        <p>
          仅将此目录从当前图库移除。原件、编辑、收藏和相簿引用都会保留。重新添加可再次查看这些照片和回收记录。
        </p>
        <div className="custom-buttons">
          <button className="text-button" onClick={() => ask(undefined)}>
            <ChevronLeft size={16} />
            返回
          </button>
          <span className="grow" />
          <button className="secondary confirm-drop" onClick={() => run('drop', drop.id)}>
            移除来源
          </button>
        </div>
      </Modal>
    )
  return (
    <Modal caption="照片来源" close={close} className="source-panel">
      {status.shallow && (
        <>
          <h4>正在浏览同一文件夹</h4>
          <p className="fine">只显示「{status.label}」的本层照片和视频，不改变原图库与浏览位置。</p>
          <div className="pref-block">
            <Row
              action="expand"
              label="打开完整文件夹"
              sub="包含子文件夹，并记入最近打开"
              icon={<FolderOpen />}
              onClick={() => run('expand')}
            />
          </div>
        </>
      )}
      {!status.demo && !status.shallow && (
        <>
          <div className="source-head">
            <strong>
              {roots.length > 1 ? '统一图库' : '当前图库'} · {roots.length} 个来源
            </strong>
            <button className="mini blue add-source" onClick={() => run('add')}>
              <FolderPlus size={16} />
              添加来源
            </button>
          </div>
          <div className="pref-block selected-roots">
            {roots.map((r) => {
              const issue = issues[r.id] ?? r.issue
              return (
                <div key={r.id} className="root-row">
                  {issue ? <Unplug size={19} className="gold" /> : <HardDrive size={19} />}
                  <button
                    className="root-open"
                    title={r.path}
                    disabled={!!issue || !r.online}
                    onClick={() => {
                      close()
                      open(page('root', r.id))
                    }}
                  >
                    <strong>{r.label}</strong>
                    <small>{r.path}</small>
                    <small className={issue ? 'gold' : ''}>
                      {issue || (!r.online ? '已连接，请刷新' : r.count.toLocaleString() + ' 项')}
                    </small>
                  </button>
                  {!!issue && (
                    <button className="mini relink" onClick={() => run('relink', r.id)}>
                      重新定位
                    </button>
                  )}
                  <Icon title={'移除来源 ' + r.label} className="drop-root" onClick={() => ask(r)}>
                    <MinusCircle size={17} />
                  </Icon>
                </div>
              )
            })}
          </div>
          <div className="source-foot">
            <span>按住 Ctrl 可多选。只读取选定目录及其子目录。</span>
            <button className="text-button" onClick={() => run('refresh')}>
              <RefreshCw size={14} />
              刷新
            </button>
          </div>
        </>
      )}
      <div className="pref-block source-options">
        <Row
          action="file"
          label="打开文件"
          sub="选择一张照片或一段视频　Ctrl + Shift + O"
          icon={<Live />}
          onClick={() => run('file')}
        />
        <Row
          label={status.demo ? '打开照片文件夹' : '切换到其他文件夹'}
          icon={<FolderOpen />}
          onClick={() => run('pick')}
        />
        <Row
          action="home"
          label="返回起始页"
          sub="关闭当前图库，不清除相簿或编辑"
          icon={<History />}
          onClick={() => run('home')}
        />
        <Row
          label="体验图库"
          icon={<Live />}
          checked={status.demo && !status.practice}
          onClick={() => run('demo')}
        />
        <Row
          label="整理练习"
          sub="使用独立样张，练习相簿不影响个人图库"
          icon={<ListChecks />}
          checked={!!status.practice}
          onClick={() => run('practice')}
        />
      </div>
      {!!status.recent.length && (
        <>
          <h4>最近打开</h4>
          <div className="pref-block">
            {status.recent.map((r) => (
              <Row
                key={r.id}
                label={r.path}
                icon={<Folder />}
                sub={r.paths.length > 1 ? r.paths.length + ' 个来源' : undefined}
                checked={r.id === status.recentId}
                onClick={() => run('recent', r.id)}
              />
            ))}
          </div>
        </>
      )}
    </Modal>
  )
}
export function SourceBar({
  roots,
  view,
  select,
  manage,
  issues,
}: {
  roots: PhotoSource[]
  view: View
  select: (id: string) => void
  manage: () => void
  issues: Record<string, string>
}) {
  const active = view.source === 'root' ? view.value : view.rootId
  return (
    <div className="source-bar">
      <div className="root-chips">
        <button aria-pressed={!active} onClick={() => select('')}>
          全部来源
        </button>
        {roots.map((r) => (
          <button
            key={r.id}
            title={r.path}
            aria-pressed={r.id === active}
            onClick={() => (!r.online || issues[r.id] ? manage() : select(r.id))}
          >
            <span>{r.label}</span>
            <small>{r.online && !issues[r.id] ? r.count.toLocaleString() : '离线'}</small>
          </button>
        ))}
      </div>
      <button className="mini manage-sources" onClick={manage}>
        <HardDrive size={14} />
        管理来源
      </button>
    </div>
  )
}
