from fastapi import APIRouter, Depends, UploadFile, File, Form, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Literal
from src.core.database import get_db
from src.core.dependencies import get_current_user
from src.models.user import User
from src.services.document_service import DocumentScope, DocumentService
from src.schemas.documents import (
    DocumentDirectory,
    DocumentOwner,
    DocumentPageResponse,
    DocumentResponse,
    FolderCreate,
    FolderEntry,
    FolderRename,
    SharingUpdate,
    UserDocumentsSummary,
)

router = APIRouter(prefix="/documents", tags=["documents"])
_FILE_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}


@router.post("", response_model=DocumentResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=200),
    folder_id: int | None = Form(None, gt=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = DocumentService(db)
    return await service.upload(file, title, current_user, folder_id)


@router.get("/me", response_model=DocumentPageResponse)
async def get_my_documents(
    page: int = 1,
    page_size: int = 10,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = DocumentService(db)
    return await service.list_my_documents(current_user, page=page, page_size=page_size)


@router.get("/users", response_model=List[UserDocumentsSummary])
async def get_documents_roster(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = DocumentService(db)
    return await service.list_roster(current_user)


@router.get("/users/{user_id}", response_model=DocumentPageResponse)
async def get_documents_for_user(
    user_id: int,
    page: int = 1,
    page_size: int = 10,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = DocumentService(db)
    return await service.list_documents_for_user(
        user_id, current_user, page=page, page_size=page_size
    )


@router.get("/browser/users", response_model=list[DocumentOwner])
async def browse_owners(
    scope: Literal["shared", "all"] = "shared",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await DocumentService(db).list_browser_owners(
        current_user, shared_only=scope == "shared"
    )


@router.get("/browser/users/{user_id}", response_model=DocumentDirectory)
async def browse_directory(
    user_id: int,
    scope: DocumentScope = "shared",
    folder_id: int | None = Query(None, gt=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await DocumentService(db).browse(current_user, user_id, folder_id, scope)


@router.post("/folders", response_model=FolderEntry, status_code=201)
async def create_folder(
    data: FolderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await DocumentService(db).create_folder(
        current_user, data.name, data.parent_id
    )


@router.patch("/{kind}/{item_id}/sharing", status_code=204)
async def set_sharing(
    kind: Literal["folders", "files"],
    item_id: int,
    data: SharingUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await DocumentService(db).set_sharing(current_user, kind, item_id, data.is_shared)
    return Response(status_code=204)


@router.patch("/folders/{folder_id}", status_code=204)
async def rename_folder(
    folder_id: int,
    data: FolderRename,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await DocumentService(db).rename_folder(current_user, folder_id, data.name)
    return Response(status_code=204)


@router.delete("/{kind}/{item_id}", status_code=204)
async def delete_item(
    kind: Literal["folders", "files"],
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await DocumentService(db).delete_item(current_user, kind, item_id)
    return Response(status_code=204)


@router.get("/{document_id}/view")
async def view_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    service = DocumentService(db)
    doc, path = await service.get_document_file(document_id, current_user)
    return FileResponse(
        path,
        media_type=service.preview_content_type(doc, path),
        filename=doc.original_filename,
        content_disposition_type="inline",
        headers=_FILE_HEADERS,
    )


@router.get("/{document_id}/download")
async def download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    doc, path = await DocumentService(db).get_document_file(document_id, current_user)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=doc.original_filename,
        headers=_FILE_HEADERS,
    )
