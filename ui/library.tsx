import { FolderOpen, Folder, HelpCircle, ListChecks, X, FileImage, Play } from 'lucide-react'
import { api, type Status } from './model'
import { Icon, Live } from './common'
type FolderOp = (op: string, id?: string) => void
export function Empty({ status, folder }: { status: Status; folder: FolderOp }) {
  const recents = status.recent
  return (
    <main className="welcome">
      <div className="welcome-hero">
        {status.notice && <span className="box-alert">{status.notice}</span>}
        <button className="print-stack" aria-label="播放实况样张" onClick={() => folder('demo')}>
          <span className="print print-left" />
          <span className="print print-right" />
          <span className="print print-main">
            <span className="glow-badge">
              <Live />
              实况
            </span>
            <span className="print-play">
              <Play size={19} fill="currentColor" />
            </span>
          </span>
        </button>
        <h1>流光相册</h1>
        <p>在 Windows 上看 iPhone 实况照片，原片留在原处。</p>
        <div className="buttons">
          <button className="primary" onClick={() => folder('pick')}>
            <FolderOpen size={20} />
            打开文件夹
          </button>
          <button
            className="open-single"
            onClick={() => folder('file')}
            title="打开照片或视频　Ctrl + Shift + O"
          >
            <FileImage size={19} />
            打开文件
          </button>
          <button className="secondary" onClick={() => folder('demo')}>
            <Live size={20} />
            体验实况照片
          </button>
        </div>
        <div className="open-hint">也可以直接拖入照片、视频或文件夹　·　按住 Ctrl 可多选文件夹</div>
        <button className="practice-link" onClick={() => folder('practice')}>
          <ListChecks size={17} />
          用样张练习选择与恢复
        </button>
      </div>
      {recents.length > 0 && (
        <div className="recent-launch">
          <div className="rec-caption">最近打开</div>
          {recents.slice(0, 3).map((r) => (
            <div key={r.id} className="recent-line">
              <button title={r.paths.join('\n')} onClick={() => folder('recent', r.id)}>
                <Folder size={17} />
                <span>{r.path}</span>
              </button>
              <Icon title="从最近打开中移除" onClick={() => folder('forget', r.id)}>
                <X size={14} />
              </Icon>
            </div>
          ))}
        </div>
      )}
      <button className="help-entry" onClick={() => api('reveal', { help: true })}>
        <HelpCircle size={17} /> 使用说明
      </button>
    </main>
  )
}
