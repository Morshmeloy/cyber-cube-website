from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional


class DocumentResponse(BaseModel):
    id: int
    title: str
    original_filename: str
    content_type: str
    size_bytes: int
    is_previewable: bool
    created_at: datetime
    user_id: int
    username: str

    class Config:
        from_attributes = True


class DocumentPageResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    page: int
    page_size: int


class DocumentUploadForm(BaseModel):
    """Данные формы загрузки (сам файл идёт отдельно, через multipart — не сюда)."""

    title: str = Field(..., min_length=1, max_length=200)


class UserDocumentsSummary(BaseModel):
    id: int
    username: str
    full_name: Optional[str]
    document_count: int


class FolderRename(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class FolderCreate(FolderRename):
    parent_id: int | None = Field(default=None, gt=0)


class SharingUpdate(BaseModel):
    is_shared: bool


class DocumentOwner(BaseModel):
    id: int
    username: str
    full_name: str | None


class FolderBreadcrumb(BaseModel):
    id: int
    name: str


class FolderEntry(FolderBreadcrumb):
    is_shared: bool
    is_effectively_shared: bool


class DocumentEntry(DocumentResponse):
    is_shared: bool
    is_effectively_shared: bool


class DocumentDirectory(BaseModel):
    sharing_blocked: bool
    is_effectively_shared: bool
    breadcrumbs: list[FolderBreadcrumb]
    folders: list[FolderEntry]
    files: list[DocumentEntry]
