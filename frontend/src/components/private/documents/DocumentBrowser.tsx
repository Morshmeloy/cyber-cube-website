import { useEffect, useState } from 'react'
import { ArrowUp, ChevronRight, Download, FileText, Folder, FolderOpen, FolderPlus, House, Link, Link2Off, MoreVertical, Pencil, Trash2, Upload } from 'lucide-react'
import { toast } from 'sonner'
import { Spinner } from '@/components/ui/spinner.tsx'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu.tsx'
import {
  documentError, downloadDocument, fetchDocumentDirectory, setDocumentSharing,
  type DocumentDirectory, type DocumentItem, type DocumentScope, type FolderItem,
} from '@/lib/documents-api.tsx'
import { DocumentCreateDialog, DocumentDeleteDialog, DocumentPreview } from './DocumentDialogs.tsx'

export type DocumentLayout = 'list' | 'grid'
const buttonClass = 'inline-flex min-h-9 items-center justify-center gap-2 rounded-lg border border-current/15 px-3 py-1.5 text-sm font-medium hover:bg-current/5 disabled:opacity-45'
const iconButtonClass = 'inline-flex h-9 w-9 items-center justify-center rounded-lg hover:bg-current/8 focus-visible:outline-2 disabled:opacity-45'
const dateFormatter = new Intl.DateTimeFormat('ru', { dateStyle: 'medium' })
const sizeFormatter = new Intl.NumberFormat('ru', { maximumFractionDigits: 1 })

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`
  if (bytes < 1024 * 1024) return `${sizeFormatter.format(bytes / 1024)} КБ`
  return `${sizeFormatter.format(bytes / (1024 * 1024))} МБ`
}

type BrowserItem = { kind: 'folders'; item: FolderItem } | { kind: 'files'; item: DocumentItem }

interface BrowserEntryProps {
  entry: BrowserItem
  layout: DocumentLayout
  canEdit: boolean
  canShare: boolean
  saving: boolean
  onOpen: () => void
  onDownload: (file: DocumentItem) => void
  onShare: () => void
  onRename: () => void
  onDelete: () => void
}

function BrowserEntry({ entry, layout, canEdit, canShare, saving, onOpen, onDownload, onShare, onRename, onDelete }: BrowserEntryProps) {
  const file = entry.kind === 'files' ? entry.item : null
  const title = entry.kind === 'folders' ? entry.item.name : entry.item.title
  const Icon = file ? FileText : Folder
  const { is_shared: shared, is_effectively_shared: visible } = entry.item
  const shareAction = visible ? 'Закрыть общий доступ' : 'Открыть общий доступ'
  const ShareIcon = visible ? Link2Off : Link
  const metadata = file
    ? `${formatSize(file.size_bytes)} · ${dateFormatter.format(new Date(file.created_at))}`
    : 'Папка'
  const grid = layout === 'grid'

  return (
    <li className={`min-w-0 border-current/12 p-2 ${grid ? 'grid gap-1 rounded-xl border bg-[var(--cab-field-bg)]/35' : 'flex items-center gap-2 border-b last:border-b-0'}`}>
      <button type="button" className={`flex min-w-0 flex-1 items-center gap-3 rounded-lg p-2 text-left hover:bg-current/5 ${grid ? 'flex-col items-start' : ''}`} onClick={onOpen} title={title}>
        <span className={`grid shrink-0 place-items-center rounded-lg ${grid ? 'h-12 w-12' : 'h-9 w-9'} ${file ? 'bg-[var(--plasma-color)]/13 text-[var(--cab-text)]' : 'bg-amber-500/15 text-amber-700 dark:text-amber-300'}`}>
          <Icon size={grid ? 25 : 19} aria-hidden="true" />
        </span>
        <span className="min-w-0 max-w-full">
          <span className="block truncate font-medium">{title}</span>
          <span className="block truncate text-xs opacity-65">{metadata}{visible && ` · ${shared ? 'Общий доступ' : 'Доступ по папке'}`}</span>
        </span>
      </button>
      {(file || canEdit) && (
        <div className={`flex shrink-0 items-center gap-1 ${grid ? 'justify-end border-t border-current/10 pt-1' : ''}`}>
          {file && <button type="button" className={iconButtonClass} title="Скачать файл" aria-label={`Скачать ${title}`} onClick={() => onDownload(file)}><Download size={17} /></button>}
          {canEdit && <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" className={iconButtonClass} disabled={saving} title="Действия" aria-label={`Действия: ${title}`}><MoreVertical size={18} /></button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="z-[70]">
              {!file && <DropdownMenuItem onSelect={onRename}><Pencil />Переименовать папку</DropdownMenuItem>}
              <DropdownMenuItem disabled={!canShare} onSelect={onShare}><ShareIcon />{shareAction}</DropdownMenuItem>
              <DropdownMenuItem variant="destructive" onSelect={onDelete}><Trash2 />{file ? 'Удалить файл' : 'Удалить папку'}</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>}
        </div>
      )}
    </li>
  )
}

interface DocumentBrowserProps {
  ownerId: number
  scope: DocumentScope
  rootLabel: string
  layout: DocumentLayout
}

export function DocumentBrowser({ ownerId, scope, rootLabel, layout }: DocumentBrowserProps) {
  const [folderId, setFolderId] = useState<number | null>(null)
  const [revision, setRevision] = useState(0)
  const [load, setLoad] = useState<{ key: string; data: DocumentDirectory } | { key: string; error: string } | null>(null)
  const [create, setCreate] = useState<'folder' | 'file' | null>(null)
  const [rename, setRename] = useState<FolderItem | null>(null)
  const [deleting, setDeleting] = useState<BrowserItem | null>(null)
  const [preview, setPreview] = useState<DocumentItem | null>(null)
  const [savingShare, setSavingShare] = useState(false)
  const canEdit = scope === 'mine'
  const key = `${ownerId}:${scope}:${folderId ?? 'root'}:${revision}`
  const current = load?.key === key ? load : null
  const directory = current && 'data' in current ? current.data : null
  const breadcrumbs = directory?.breadcrumbs ?? []
  const folderName = breadcrumbs.at(-1)?.name ?? rootLabel
  const parentId = breadcrumbs.at(-2)?.id ?? null
  const entries: BrowserItem[] = directory ? [
    ...directory.folders.map((item) => ({ kind: 'folders' as const, item })),
    ...directory.files.map((item) => ({ kind: 'files' as const, item })),
  ] : []

  useEffect(() => {
    const request = new AbortController()
    void fetchDocumentDirectory(ownerId, scope, folderId, request.signal).then((data) => {
      if (!request.signal.aborted) setLoad({ key, data })
    }).catch((error: unknown) => {
      if (!request.signal.aborted) setLoad({ key, error: documentError(error, 'Не удалось открыть список документов.') })
    })
    return () => request.abort()
  }, [key, ownerId, scope, folderId])

  async function download(file: DocumentItem) {
    try {
      await downloadDocument(file.id, file.original_filename)
    } catch (error) {
      toast.error(documentError(error, 'Не удалось скачать файл.'))
    }
  }

  async function changeSharing(entry: BrowserItem) {
    if (savingShare) return
    const share = !entry.item.is_effectively_shared
    setSavingShare(true)
    try {
      await setDocumentSharing(entry.kind, entry.item.id, share)
      toast.success(entry.kind === 'folders'
        ? (share ? 'Открыт доступ к папке и её содержимому.' : 'Доступ к папке и её содержимому закрыт.')
        : (share ? 'Общий доступ открыт.' : 'Общий доступ закрыт.'))
      setRevision((value) => value + 1)
    } catch (error) {
      toast.error(documentError(error, 'Не удалось изменить доступ.'))
    } finally {
      setSavingShare(false)
    }
  }

  function open(entry: BrowserItem) {
    if (entry.kind === 'folders') setFolderId(entry.item.id)
    else if (entry.item.is_previewable) setPreview(entry.item)
    else void download(entry.item)
  }

  return (
    <section aria-label={rootLabel}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-current/12 bg-[var(--cab-field-bg)]/45 p-2">
        <nav className="flex min-w-0 flex-wrap items-center gap-1.5 text-sm" aria-label="Путь к папке">
          {folderId !== null && <button type="button" aria-label="На уровень выше" title="На уровень выше" className={iconButtonClass} onClick={() => setFolderId(parentId)}><ArrowUp size={17} /></button>}
          <button type="button" className="inline-flex items-center gap-2 rounded px-2 py-1.5 hover:bg-current/5" aria-current={folderId === null ? 'page' : undefined} onClick={() => setFolderId(null)}><House size={16} />{rootLabel}</button>
          {breadcrumbs.map((folder) => (
            <span className="inline-flex min-w-0 items-center gap-1" key={folder.id}>
              <ChevronRight className="shrink-0 opacity-50" size={14} />
              <button type="button" className="max-w-[35vw] truncate rounded px-2 py-1.5 hover:bg-current/5" title={folder.name} aria-current={folder.id === folderId ? 'page' : undefined} onClick={() => setFolderId(folder.id)}>{folder.name}</button>
            </span>
          ))}
        </nav>
        {canEdit && directory && <div className="flex flex-wrap gap-2">
          <button type="button" className={buttonClass} onClick={() => setCreate('folder')}><FolderPlus size={16} />Новая папка</button>
          <button type="button" className={buttonClass} onClick={() => setCreate('file')}><Upload size={16} />Загрузить файл</button>
        </div>}
      </div>
      {canEdit && directory?.is_effectively_shared && <p className="mb-3 text-xs opacity-70">Общий доступ к этой папке открыт.</p>}
      {canEdit && directory?.sharing_blocked && <p className="mb-3 text-xs opacity-70">Общий доступ к этой папке и её содержимому закрыт.</p>}
      {!current && <p role="status" className="flex items-center gap-2 p-4"><Spinner /> Открываем папку…</p>}
      {current && 'error' in current && <div className="space-y-2 rounded-xl border border-current/15 p-4">
        <p role="alert">{current.error}</p>
        <button type="button" className={buttonClass} onClick={() => setRevision((value) => value + 1)}>Повторить</button>
      </div>}
      {directory && (entries.length ? (
        <ul className={layout === 'grid' ? 'grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5' : 'overflow-hidden rounded-xl border border-current/12'}>
          {entries.map((entry) => <BrowserEntry key={`${entry.kind}:${entry.item.id}`} entry={entry} layout={layout} canEdit={canEdit}
            canShare={!directory.sharing_blocked && (entry.kind === 'folders' || !directory.is_effectively_shared)}
            saving={savingShare} onOpen={() => open(entry)} onDownload={(file) => void download(file)}
            onShare={() => void changeSharing(entry)} onRename={() => { if (entry.kind === 'folders') setRename(entry.item) }}
            onDelete={() => setDeleting(entry)} />)}
        </ul>
      ) : <div className="grid min-h-40 place-content-center justify-items-center gap-2 rounded-xl border border-dashed border-current/20 p-5 text-center text-sm opacity-70">
        <FolderOpen size={29} aria-hidden="true" />{scope === 'shared' && folderId === null ? 'Открытых документов нет.' : 'Эта папка пока пуста.'}
      </div>)}
      {create && <DocumentCreateDialog mode={create} folderId={folderId} location={folderName} onClose={() => setCreate(null)} onCreated={() => {
        setCreate(null)
        setRevision((value) => value + 1)
      }} />}
      {rename && <DocumentCreateDialog mode="rename" folderId={rename.id} initialName={rename.name} location={rename.name}
        onClose={() => setRename(null)} onCreated={() => {
          setRename(null)
          setRevision((value) => value + 1)
        }} />}
      {deleting && <DocumentDeleteDialog kind={deleting.kind} id={deleting.item.id}
        title={deleting.kind === 'folders' ? deleting.item.name : deleting.item.title}
        onClose={() => setDeleting(null)} onDeleted={() => {
          setDeleting(null)
          setRevision((value) => value + 1)
        }} />}
      {preview && <DocumentPreview key={preview.id} file={preview} onClose={() => setPreview(null)} onDownload={(file) => void download(file)} />}
    </section>
  )
}
