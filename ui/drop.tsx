import { useEffect, useRef, useState } from 'react'
import { FolderInput } from 'lucide-react'
import type { Notify } from './model'

type Bridge = {
  postMessageWithAdditionalObjects: (key: string, files: FileList) => void
  addEventListener: (key: 'message', handler: (e: MessageEvent) => void) => void
  removeEventListener: (key: 'message', handler: (e: MessageEvent) => void) => void
}

// Ordinary HTML drag events cannot supply a local path. The native host reads
// WebView2 file objects and hands back a short-lived, single-use selection ID.
export function FileDrop({
  blocked,
  open,
  notify,
}: {
  blocked: boolean
  open: (token: string) => void
  notify: Notify
}) {
  const [over, setOver] = useState(false)
  const props = useRef({ blocked, open, notify })
  props.current = { blocked, open, notify }
  useEffect(() => {
    const w = window as Window & { chrome?: { webview?: Bridge } }
    const bridge = w.chrome?.webview
    const busy = () =>
      props.current.blocked ||
      !!document.querySelector('.viewer.editing, .scrim, .select-mode.active, .duo, .task-chip .spinbox')
    let timer = 0
    let depth = 0
    const external = (e: DragEvent) => e.dataTransfer?.types.includes('Files')
    function enter(e: DragEvent) {
      if (!external(e)) return
      e.preventDefault()
      depth++
      setOver(!busy())
    }
    function leave() {
      depth = Math.max(0, depth - 1)
      if (!depth) setOver(false)
    }
    function drag(e: DragEvent) {
      if (!external(e)) return
      e.preventDefault()
      if (e.dataTransfer) e.dataTransfer.dropEffect = busy() ? 'none' : 'copy'
    }
    function reset() {
      depth = 0
      setOver(false)
    }
    function receive(e: MessageEvent) {
      if (e.data?.type !== 'luma-drop' || typeof e.data.token !== 'string') return
      window.clearTimeout(timer)
      if (!busy()) props.current.open(e.data.token)
    }
    function drop(e: DragEvent) {
      reset()
      if (!external(e)) return
      e.preventDefault()
      if (busy()) {
        props.current.notify('请先完成当前操作，再拖入照片或文件夹')
        return
      }
      try {
        if (!bridge?.postMessageWithAdditionalObjects || !e.dataTransfer?.files.length) throw Error()
        window.clearTimeout(timer)
        timer = window.setTimeout(() => props.current.notify('未收到文件，请改用“打开文件”'), 2200)
        bridge.postMessageWithAdditionalObjects('FilesDropped', e.dataTransfer.files)
      } catch {
        window.clearTimeout(timer)
        props.current.notify('无法直接拖入，请使用“打开文件”或“打开文件夹”')
      }
    }
    bridge?.addEventListener('message', receive)
    window.addEventListener('dragenter', enter)
    window.addEventListener('dragover', drag)
    window.addEventListener('dragleave', leave)
    window.addEventListener('dragend', reset)
    window.addEventListener('drop', drop)
    return () => {
      window.clearTimeout(timer)
      bridge?.removeEventListener('message', receive)
      window.removeEventListener('dragenter', enter)
      window.removeEventListener('dragover', drag)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('dragend', reset)
      window.removeEventListener('drop', drop)
    }
  }, [])
  return over ? (
    <div className="file-drop" role="status">
      <FolderInput size={46} />
      <strong>松开以打开照片、视频或文件夹</strong>
      <span>只读取原位置的文件</span>
    </div>
  ) : null
}
