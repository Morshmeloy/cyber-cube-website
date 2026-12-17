from typing import List, Literal, Tuple
from pathlib import Path
from fastapi import HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from src.repositories.document_repository import DocumentRepository
from src.repositories.audit_repository import AuditRepository
from src.schemas.documents import (
    DocumentDirectory,
    DocumentEntry,
    DocumentOwner,
    DocumentPageResponse,
    DocumentResponse,
    FolderBreadcrumb,
    FolderEntry,
    UserDocumentsSummary,
)
from src.models.user import User
from src.models.documents import Document, DocumentFolder
from src.services.document_storage import (
    PREVIEWABLE_CONTENT_TYPES,
    detect_preview_type,
    get_file_path,
    save_uploaded_file,
)

DocumentScope = Literal["mine", "shared", "all"]


def is_document_previewable(content_type: str) -> bool:
    return content_type in PREVIEWABLE_CONTENT_TYPES


def _document_to_response(doc: Document) -> DocumentResponse:
    return DocumentResponse(
        id=doc.id,
        title=doc.title,
        original_filename=doc.original_filename,
        content_type=doc.content_type,
        size_bytes=doc.size_bytes,
        is_previewable=is_document_previewable(doc.content_type),
        created_at=doc.created_at,
        user_id=doc.user_id,
        username=doc.user.username,
    )


def _can_view_all(current_user: User) -> bool:
    return current_user.role.is_system or current_user.role.can_view_all_documents


class DocumentService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.document_repo = DocumentRepository(db)
        self.audit_repo = AuditRepository(db)

    async def upload(
        self,
        file: UploadFile,
        title: str,
        current_user: User,
        folder_id: int | None = None,
    ) -> DocumentResponse:
        title = title.strip()
        original_filename = file.filename or ""
        if not title:
            raise HTTPException(status_code=422, detail="Введите название документа")
        if len(original_filename) > 255:
            raise HTTPException(status_code=422, detail="Слишком длинное имя файла")
        if folder_id is not None:
            await self._owned_folder(current_user.id, folder_id)
        stored_filename, size_bytes, content_type = await save_uploaded_file(file)
        try:
            doc = await self.document_repo.create(
                user_id=current_user.id,
                folder_id=folder_id,
                title=title,
                stored_filename=stored_filename,
                original_filename=original_filename or stored_filename,
                content_type=content_type,
                size_bytes=size_bytes,
            )
            doc.user = current_user
            await self.audit_repo.log(
                user_id=current_user.id,
                action="document_uploaded",
                entity_type="document",
                entity_id=doc.id,
                details={"title": title, "original_filename": doc.original_filename},
                commit=False,
            )
            await self.db.flush()
        except BaseException:
            get_file_path(stored_filename).unlink(missing_ok=True)
            raise
        await self.db.commit()
        return _document_to_response(doc)

    async def _owned_folder(self, user_id: int, folder_id: int) -> DocumentFolder:
        folder = await self.document_repo.get_folder(user_id, folder_id)
        if folder is None:
            raise HTTPException(status_code=404, detail="Папка не найдена")
        return folder

    async def create_folder(
        self, current_user: User, name: str, parent_id: int | None
    ) -> FolderEntry:
        name = name.strip()
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            raise HTTPException(status_code=422, detail="Некорректное название папки")
        parent_path = []
        if parent_id is not None:
            parent_path = await self.document_repo.folder_path(
                current_user.id, parent_id
            )
            if not parent_path:
                raise HTTPException(status_code=404, detail="Папка не найдена")
        folder = await self.document_repo.create_folder(
            current_user.id, name, parent_id
        )
        await self.db.commit()
        return self._folder_entry(folder, any(item.is_shared for item in parent_path))

    @staticmethod
    def _folder_entry(folder: DocumentFolder, parent_shared: bool) -> FolderEntry:
        return FolderEntry(
            id=folder.id,
            name=folder.name,
            is_shared=folder.is_shared,
            is_effectively_shared=folder.is_shared or parent_shared,
        )

    async def set_sharing(
        self,
        current_user: User,
        kind: Literal["folders", "files"],
        item_id: int,
        is_shared: bool,
    ) -> None:
        if kind == "folders":
            item = await self._owned_folder(current_user.id, item_id)
        else:
            item = await self.document_repo.get_by_id(item_id)
            if item is None or item.user_id != current_user.id:
                raise HTTPException(status_code=404, detail="Документ не найден")
        item.is_shared = is_shared
        await self.db.commit()

    async def list_browser_owners(
        self, current_user: User, *, shared_only: bool
    ) -> list[DocumentOwner]:
        if not shared_only and not _can_view_all(current_user):
            raise HTTPException(
                status_code=403, detail="Нет доступа ко всем документам"
            )
        users = await self.document_repo.list_owners(
            current_user.id, shared_only=shared_only
        )
        return [
            DocumentOwner(id=user.id, username=user.username, full_name=user.full_name)
            for user in users
        ]

    async def browse(
        self,
        current_user: User,
        owner_id: int,
        folder_id: int | None,
        scope: DocumentScope,
    ) -> DocumentDirectory:
        if scope == "mine" and owner_id != current_user.id:
            raise HTTPException(
                status_code=403, detail="Это пространство другого пользователя"
            )
        if scope == "all" and not _can_view_all(current_user):
            raise HTTPException(
                status_code=403, detail="Нет доступа ко всем документам"
            )
        if scope == "all" and await self.db.get(User, owner_id) is None:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        path = []
        parent_shared = False
        if folder_id is not None:
            path = await self.document_repo.folder_path(owner_id, folder_id)
            if not path:
                raise HTTPException(status_code=404, detail="Папка не найдена")
            first_shared = next(
                (i for i, folder in enumerate(path) if folder.is_shared), None
            )
            parent_shared = first_shared is not None
            if scope == "shared":
                if first_shared is None:
                    raise HTTPException(status_code=404, detail="Папка не найдена")
                path = path[first_shared:]
        folders, files = await self.document_repo.list_directory(
            owner_id,
            folder_id,
            shared_root=scope == "shared" and folder_id is None,
        )
        return DocumentDirectory(
            is_effectively_shared=parent_shared,
            breadcrumbs=[
                FolderBreadcrumb(id=folder.id, name=folder.name) for folder in path
            ],
            folders=[self._folder_entry(folder, parent_shared) for folder in folders],
            files=[
                DocumentEntry(
                    **_document_to_response(doc).model_dump(),
                    is_shared=doc.is_shared,
                    is_effectively_shared=doc.is_shared or parent_shared,
                )
                for doc in files
            ],
        )

    async def list_my_documents(
        self, current_user: User, page: int = 1, page_size: int = 10
    ) -> DocumentPageResponse:
        docs, total = await self.document_repo.list_for_user(
            current_user.id, page, page_size
        )
        return DocumentPageResponse(
            items=[_document_to_response(d) for d in docs],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def list_roster(self, current_user: User) -> List[UserDocumentsSummary]:
        if not _can_view_all(current_user):
            return []
        rows = await self.document_repo.list_users_with_counts(current_user.id)
        return [
            UserDocumentsSummary(
                id=u.id,
                username=u.username,
                full_name=u.full_name,
                document_count=count,
            )
            for u, count in rows
        ]

    async def list_documents_for_user(
        self,
        target_user_id: int,
        current_user: User,
        page: int = 1,
        page_size: int = 10,
    ) -> DocumentPageResponse:
        if target_user_id != current_user.id and not _can_view_all(current_user):
            raise HTTPException(
                status_code=403, detail="Нет доступа к документам этого пользователя"
            )
        docs, total = await self.document_repo.list_for_user(
            target_user_id, page, page_size
        )
        return DocumentPageResponse(
            items=[_document_to_response(d) for d in docs],
            total=total,
            page=page,
            page_size=page_size,
        )

    async def get_document_file(
        self, document_id: int, current_user: User
    ) -> Tuple[Document, Path]:
        doc = await self.document_repo.get_by_id(document_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="Документ не найден")
        if (
            doc.user_id != current_user.id
            and not _can_view_all(current_user)
            and not doc.is_shared
        ):
            ancestors = []
            if doc.folder_id is not None:
                ancestors = await self.document_repo.folder_path(
                    doc.user_id, doc.folder_id
                )
            if not any(folder.is_shared for folder in ancestors):
                raise HTTPException(status_code=404, detail="Документ не найден")
        path = get_file_path(doc.stored_filename)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Файл отсутствует в хранилище")
        return doc, path

    @staticmethod
    def preview_content_type(doc: Document, path: Path) -> str:
        if is_document_previewable(doc.content_type):
            with path.open("rb") as file:
                content_type = detect_preview_type(file.read(16))
            if content_type == doc.content_type:
                return content_type
        raise HTTPException(status_code=400, detail="Этот формат можно только скачать")
