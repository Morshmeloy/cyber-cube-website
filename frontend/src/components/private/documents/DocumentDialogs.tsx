import { useEffect, useState, type FormEvent } from 'react'
import { Download, Maximize, Minimize } from 'lucide-react'
import { Spinner } from '@/components/ui/spinner.tsx'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog.tsx'
import {
  createDocumentFolder, deleteDocumentItem, documentError, fetchDocumentPreviewUrl, renameDocumentFolder, uploadDocument,
  type DocumentItem, type DocumentKind,
} from '@/lib/documents-api.tsx'

const dialogClass = 'bg-[var(--cab-panel)] text-[var(--cab-text)] ring-[var(--cab-text)]/20'
const fieldClass = 'block w-full rounded-lg border border-current/20 bg-[var(--cab-field-bg)] px-3 py-2'

interface DocumentCreateDialogProps {
  mode: 'folder' | 'file' | 'rename'
  initialName?: string
  folderId: number | null
  location: string
  onClose: () => void
  onCreated: () => void
}

export function DocumentCreateDialog({ mode, folderId, location, initialName = '', onClose, onCreated }: DocumentCreateDialogProps) {
  const [name, setName] = useState(initialName)
  const [file, setFile] = useState<File | null>(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const isFolder = mode !== 'file'
  const heading = { folder: 'Новая папка', file: 'Загрузить файл', rename: 'Переименовать папку' }[mode]
  const submitLabel = { folder: 'Создать папку', file: 'Загрузить', rename: 'Сохранить' }[mode]
  const errorLabel = { folder: 'Не удалось создать папку.', file: 'Не удалось загрузить файл.', rename: 'Не удалось переименовать папку.' }[mode]

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const title = name.trim()
    if (saving || !title || (!isFolder && !file)) return
    setSaving(true)
    setError('')
    try {
      if (mode === 'rename' && folderId !== null) await renameDocumentFolder(folderId, title)
      else if (mode === 'folder') await createDocumentFolder(title, folderId)
      else if (file) await uploadDocument(file, title, folderId)
      onCreated()
    } catch (reason) {
      setError(documentError(reason, errorLabel))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !saving) onClose() }}>
      <DialogContent className={dialogClass} showCloseButton={false}>
        <DialogTitle className="text-lg font-semibold">{heading}</DialogTitle>
        <DialogDescription className="break-words text-[var(--cab-text)]/65">{mode === 'rename' ? 'Папка · ' : 'Место сохранения · '}{location}</DialogDescription>
        <form className="space-y-4" onSubmit={(event) => void submit(event)}>
          {!isFolder && (
            <label className="block space-y-1.5">
              <span>Файл до 9 МиБ</span>
              <input type="file" required disabled={saving} className={fieldClass} onChange={(event) => {
                const next = event.target.files?.[0] ?? null
                setFile(next)
                if (!name && next) setName(next.name.slice(0, 200))
              }} />
            </label>
          )}
          <label className="block space-y-1.5">
            <span>Название</span>
            <input required maxLength={200} disabled={saving} className={fieldClass} value={name} onChange={(event) => setName(event.target.value)} />
          </label>
          {error && <p role="alert" className="text-red-500">{error}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" className="rounded-lg px-3 py-2 hover:bg-current/5" onClick={onClose} disabled={saving}>Отмена</button>
            <button type="submit" disabled={saving || !name.trim() || (!isFolder && !file)} className="inline-flex items-center gap-2 rounded-lg bg-[var(--plasma-color,#3b6e8f)] px-3 py-2 font-semibold text-white disabled:opacity-50">
              {saving && <Spinner />}{submitLabel}
            </button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

interface DocumentDeleteDialogProps {
  kind: DocumentKind
  id: number
  title: string
  onClose: () => void
  onDeleted: () => void
}

export function DocumentDeleteDialog({ kind, id, title, onClose, onDeleted }: DocumentDeleteDialogProps) {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const isFolder = kind === 'folders'

  async function remove() {
    setSaving(true)
    setError('')
    try {
      await deleteDocumentItem(kind, id)
      onDeleted()
    } catch (reason) {
      setError(documentError(reason, 'Не удалось удалить.'))
    } finally {
      setSaving(false)
    }
  }

  return <Dialog open onOpenChange={(open) => { if (!open && !saving) onClose() }}>
    <DialogContent className={dialogClass} showCloseButton={false}>
      <DialogTitle className="text-lg font-semibold">{isFolder ? 'Удалить папку?' : 'Удалить файл?'}</DialogTitle>
      <DialogDescription className="break-words text-[var(--cab-text)]/75">
        {isFolder ? `Папка «${title}» будет удалена со всеми вложенными папками и файлами.` : `Файл «${title}» будет удалён.`}
      </DialogDescription>
      {error && <p role="alert" className="text-red-500">{error}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" className="rounded-lg px-3 py-2 hover:bg-current/5" onClick={onClose} disabled={saving}>Отмена</button>
        <button type="button" disabled={saving} className="inline-flex items-center gap-2 rounded-lg bg-red-700 px-3 py-2 font-semibold text-white disabled:opacity-50" onClick={() => void remove()}>
          {saving && <Spinner />}Удалить
        </button>
      </div>
    </DialogContent>
  </Dialog>
}

interface DocumentPreviewProps {
  file: DocumentItem
  onClose: () => void
  onDownload: (file: DocumentItem) => void
}

export function DocumentPreview({ file, onClose, onDownload }: DocumentPreviewProps) {
  const [result, setResult] = useState<{ url: string } | { error: string } | null>(null)
  const [expanded, setExpanded] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    let previewUrl: string | undefined
    void fetchDocumentPreviewUrl(file.id, request.signal).then((url) => {
      if (request.signal.aborted) URL.revokeObjectURL(url)
      else {
        previewUrl = url
        setResult({ url })
      }
    }).catch((error: unknown) => {
      if (!request.signal.aborted) setResult({ error: documentError(error, 'Предпросмотр недоступен. Попробуйте скачать файл.') })
    })
    return () => {
      request.abort()
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
  }, [file.id])

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className={`${dialogClass} grid-rows-[auto_minmax(0,1fr)] ${expanded ? 'h-[96dvh] sm:max-w-[96vw]' : 'h-[82dvh] sm:max-w-4xl'}`}>
        <div className="flex min-w-0 flex-wrap items-center gap-2 pr-9">
          <DialogTitle className="min-w-0 flex-1 truncate text-base font-semibold" title={file.title}>{file.title}</DialogTitle>
          <DialogDescription className="sr-only">Предпросмотр документа</DialogDescription>
          <button type="button" className="rounded p-2 hover:bg-current/5" title="Скачать файл" aria-label="Скачать файл" onClick={() => onDownload(file)}><Download size={18} /></button>
          <button type="button" className="rounded p-2 hover:bg-current/5" title={expanded ? 'Свернуть' : 'Развернуть'} aria-label={expanded ? 'Свернуть' : 'Развернуть'} onClick={() => setExpanded(!expanded)}>
            {expanded ? <Minimize size={18} /> : <Maximize size={18} />}
          </button>
        </div>
        <div className="grid min-h-0 items-center overflow-hidden rounded-lg bg-[var(--cab-field-bg)]">
          {!result ? <p role="status" className="flex justify-center gap-2 p-4"><Spinner /> Открываем файл…</p>
            : 'error' in result ? <p role="alert" className="p-4 text-center">{result.error}</p>
            : file.content_type.startsWith('image/') ? <img src={result.url} alt={file.title} className="mx-auto h-full min-h-0 max-w-full object-contain" />
            : <iframe src={result.url} title={file.title} className="h-full w-full border-0" />}
        </div>
      </DialogContent>
    </Dialog>
  )
}
