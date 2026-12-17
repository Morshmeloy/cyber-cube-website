import { useEffect, useState } from 'react'
import { ArrowLeft, ChevronRight, LayoutGrid, List, UserRound, Users } from 'lucide-react'
import { Spinner } from '@/components/ui/spinner.tsx'
import { getUser } from '@/lib/auth.tsx'
import { documentError, fetchDocumentOwners, type DocumentOwner, type DocumentScope } from '@/lib/documents-api.tsx'
import { DocumentBrowser, type DocumentLayout } from './documents/DocumentBrowser.tsx'

const labels: Record<DocumentScope, string> = {
  mine: 'Мои документы', shared: 'Общие документы', all: 'Все документы',
}
const modeClass = 'min-h-9 rounded-lg px-3 py-1.5 text-sm font-medium hover:bg-current/5 aria-pressed:bg-current/10'

function ownerName(owner: DocumentOwner) {
  return owner.full_name || owner.username
}

function DocumentOwners({ scope, onSelect }: { scope: 'shared' | 'all'; onSelect: (owner: DocumentOwner) => void }) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ owners: DocumentOwner[] } | { error: string } | null>(null)
  useEffect(() => {
    const request = new AbortController()
    void fetchDocumentOwners(scope, request.signal).then((owners) => {
      if (!request.signal.aborted) setResult({ owners })
    }).catch((error: unknown) => {
      if (!request.signal.aborted) setResult({ error: documentError(error, 'Не удалось загрузить список сотрудников.') })
    })
    return () => request.abort()
  }, [scope, attempt])

  if (!result) return <p role="status" className="flex items-center gap-2 p-4"><Spinner /> Загружаем сотрудников…</p>
  if ('error' in result) return <div className="space-y-2 rounded-xl border border-current/15 p-4">
    <p role="alert">{result.error}</p>
    <button className={modeClass} type="button" onClick={() => { setResult(null); setAttempt((value) => value + 1) }}>Повторить</button>
  </div>
  if (!result.owners.length) return <div className="grid min-h-40 place-content-center justify-items-center gap-2 rounded-xl border border-dashed border-current/20 p-5 text-center text-sm opacity-70">
    <Users size={26} aria-hidden="true" />{scope === 'shared' ? 'Пока никто не открыл доступ к документам.' : 'Других сотрудников пока нет.'}
  </div>

  return <ul className="overflow-hidden rounded-xl border border-current/12" aria-label="Сотрудники">
    {result.owners.map((owner) => <li className="border-b border-current/12 last:border-b-0" key={owner.id}>
      <button type="button" className="flex w-full items-center gap-3 p-3 text-left hover:bg-current/5" onClick={() => onSelect(owner)}>
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-current/7"><UserRound size={17} aria-hidden="true" /></span>
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">{ownerName(owner)}</span>
          {owner.full_name && <span className="block truncate text-xs opacity-65">{owner.username}</span>}
        </span>
        <ChevronRight className="opacity-55" size={17} aria-hidden="true" />
      </button>
    </li>)}
  </ul>
}

export function DocsPage() {
  const currentUser = getUser()
  const [layout, setLayout] = useState<DocumentLayout>('list')
  const [selectedScope, setSelectedScope] = useState<DocumentScope>('mine')
  const [owner, setOwner] = useState<DocumentOwner | null>(null)
  if (!currentUser) return null

  const canViewAll = currentUser.role.isSystem || currentUser.role.canViewAllDocuments
  const scopes: DocumentScope[] = canViewAll ? ['mine', 'shared', 'all'] : ['mine', 'shared']
  const scope = scopes.includes(selectedScope) ? selectedScope : 'mine'
  const browsingFiles = scope === 'mine' || owner !== null

  return <div className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <nav className="flex flex-wrap gap-1" aria-label="Разделы документов">
        {scopes.map((value) => <button key={value} type="button" className={modeClass} aria-pressed={scope === value}
          onClick={() => { if (scope !== value) { setOwner(null); setSelectedScope(value) } }}>{labels[value]}</button>)}
      </nav>
      {browsingFiles && <div className="inline-flex rounded-lg border border-current/15 p-0.5" role="group" aria-label="Вид документов">
        <button type="button" aria-pressed={layout === 'list'} onClick={() => setLayout('list')} className="rounded-md p-2 hover:bg-current/5 aria-pressed:bg-current/10" title="Список" aria-label="Список"><List size={18} /></button>
        <button type="button" aria-pressed={layout === 'grid'} onClick={() => setLayout('grid')} className="rounded-md p-2 hover:bg-current/5 aria-pressed:bg-current/10" title="Плитки" aria-label="Плитки"><LayoutGrid size={18} /></button>
      </div>}
    </div>
    {scope === 'mine' ? <DocumentBrowser key={`mine:${currentUser.id}`} ownerId={currentUser.id} scope={scope} rootLabel={labels.mine} layout={layout} />
      : owner ? <>
        <button type="button" className={`${modeClass} inline-flex items-center gap-2`} onClick={() => setOwner(null)}><ArrowLeft size={16} /> К списку сотрудников</button>
        <DocumentBrowser key={`${scope}:${owner.id}`} ownerId={owner.id} scope={scope} rootLabel={ownerName(owner)} layout={layout} />
      </> : <DocumentOwners key={scope} scope={scope} onSelect={setOwner} />}
  </div>
}
