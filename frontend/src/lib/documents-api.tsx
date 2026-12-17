import axios from 'axios'
import { apiClient } from './http-client.tsx'

export type DocumentScope = 'mine' | 'shared' | 'all'
export type DocumentKind = 'folders' | 'files'

export interface DocumentOwner {
  id: number
  username: string
  full_name: string | null
}

export interface SharingState {
  id: number
  is_shared: boolean
  is_effectively_shared: boolean
}

interface FolderBreadcrumb {
  id: number
  name: string
}

export type FolderItem = FolderBreadcrumb & SharingState

export interface DocumentItem extends SharingState {
  title: string
  original_filename: string
  content_type: string
  size_bytes: number
  is_previewable: boolean
  created_at: string
}

export interface DocumentDirectory {
  sharing_blocked: boolean
  is_effectively_shared: boolean
  breadcrumbs: FolderBreadcrumb[]
  folders: FolderItem[]
  files: DocumentItem[]
}

export async function fetchDocumentDirectory(
  ownerId: number, scope: DocumentScope, folderId: number | null, signal: AbortSignal,
): Promise<DocumentDirectory> {
  const { data } = await apiClient.get<DocumentDirectory>(`/documents/browser/users/${ownerId}`, {
    params: { scope, folder_id: folderId ?? undefined }, signal,
  })
  return data
}

export async function fetchDocumentOwners(scope: 'shared' | 'all', signal: AbortSignal): Promise<DocumentOwner[]> {
  const { data } = await apiClient.get<DocumentOwner[]>('/documents/browser/users', { params: { scope }, signal })
  return data
}

export async function createDocumentFolder(name: string, parentId: number | null): Promise<void> {
  await apiClient.post('/documents/folders', { name, parent_id: parentId })
}

export async function uploadDocument(file: File, title: string, folderId: number | null): Promise<void> {
  const form = new FormData()
  form.append('file', file)
  form.append('title', title)
  if (folderId !== null) form.append('folder_id', String(folderId))
  await apiClient.post('/documents', form)
}

export async function setDocumentSharing(kind: DocumentKind, id: number, isShared: boolean): Promise<void> {
  await apiClient.patch(`/documents/${kind}/${id}/sharing`, { is_shared: isShared })
}

export async function renameDocumentFolder(id: number, name: string): Promise<void> {
  await apiClient.patch(`/documents/folders/${id}`, { name })
}

export async function deleteDocumentItem(kind: DocumentKind, id: number): Promise<void> {
  await apiClient.delete(`/documents/${kind}/${id}`)
}

export async function fetchDocumentPreviewUrl(id: number, signal: AbortSignal): Promise<string> {
  const response = await apiClient.get<Blob>(`/documents/${id}/view`, { responseType: 'blob', signal })
  return URL.createObjectURL(response.data)
}

export async function downloadDocument(id: number, filename: string): Promise<void> {
  const response = await apiClient.get<Blob>(`/documents/${id}/download`, { responseType: 'blob' })
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function documentError(error: unknown, fallback: string): string {
  if (!axios.isAxiosError(error)) return fallback
  if (!error.response) return 'Не удалось подключиться к серверу.'
  const { status, data } = error.response
  if (status === 403 || status === 404) return 'Запись недоступна или больше не существует.'
  if (status === 413) return 'Файл превышает лимит загрузки в 9 МиБ.'
  if (typeof data?.detail === 'string') return data.detail
  return fallback
}
