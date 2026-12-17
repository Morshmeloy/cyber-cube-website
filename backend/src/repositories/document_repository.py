from typing import List, Optional, Tuple
from sqlalchemy import case, func, or_, select, union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from src.models.documents import Document, DocumentFolder
from src.models.user import User


class DocumentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        *,
        user_id: int,
        title: str,
        stored_filename: str,
        original_filename: str,
        content_type: str,
        size_bytes: int,
        folder_id: int | None = None,
    ) -> Document:
        doc = Document(
            user_id=user_id,
            folder_id=folder_id,
            title=title,
            stored_filename=stored_filename,
            original_filename=original_filename,
            content_type=content_type,
            size_bytes=size_bytes,
        )
        self.db.add(doc)
        await self.db.flush()
        return doc

    async def list_for_user(
        self, user_id: int, page: int = 1, page_size: int = 10
    ) -> Tuple[List[Document], int]:
        total = (
            await self.db.execute(
                select(func.count(Document.id)).where(Document.user_id == user_id)
            )
        ).scalar_one()
        result = await self.db.execute(
            select(Document)
            .options(selectinload(Document.user))
            .where(Document.user_id == user_id)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return result.scalars().all(), total

    async def get_by_id(self, document_id: int) -> Optional[Document]:
        result = await self.db.execute(
            select(Document)
            .options(selectinload(Document.user))
            .where(Document.id == document_id)
        )
        return result.scalar_one_or_none()

    async def list_users_with_counts(
        self, current_user_id: int
    ) -> List[Tuple[User, int]]:
        """(User, кол-во документов) по всем пользователям — текущий пользователь всегда
        первым в списке, остальные по алфавиту username."""
        current_user_first = case((User.id == current_user_id, 0), else_=1)
        result = await self.db.execute(
            select(User, func.count(Document.id))
            .outerjoin(Document, Document.user_id == User.id)
            .group_by(User.id)
            .order_by(current_user_first, User.username)
        )
        return result.all()

    async def create_folder(
        self, user_id: int, name: str, parent_id: int | None
    ) -> DocumentFolder:
        folder = DocumentFolder(user_id=user_id, name=name, parent_id=parent_id)
        self.db.add(folder)
        await self.db.flush()
        return folder

    async def get_folder(self, user_id: int, folder_id: int) -> DocumentFolder | None:
        return await self.db.scalar(
            select(DocumentFolder).where(
                DocumentFolder.user_id == user_id,
                DocumentFolder.id == folder_id,
            )
        )

    async def folder_path(self, user_id: int, folder_id: int) -> list[DocumentFolder]:
        """Return the ancestors from the root to the requested folder."""
        path = (
            select(DocumentFolder.id, DocumentFolder.parent_id)
            .where(
                DocumentFolder.user_id == user_id,
                DocumentFolder.id == folder_id,
            )
            .cte(recursive=True)
        )
        path = path.union(
            select(DocumentFolder.id, DocumentFolder.parent_id)
            .join(
                path,
                DocumentFolder.id == path.c.parent_id,
            )
            .where(DocumentFolder.user_id == user_id)
        )
        rows = (
            await self.db.scalars(
                select(DocumentFolder).join(path, DocumentFolder.id == path.c.id)
            )
        ).all()
        by_id = {folder.id: folder for folder in rows}
        result = []
        next_id = folder_id
        while next_id in by_id:
            folder = by_id.pop(next_id)
            result.append(folder)
            next_id = folder.parent_id
        return list(reversed(result))

    @staticmethod
    def _shared_folders(user_id: int | None = None):
        """Include explicitly shared folders and all descendants, once each."""
        seed = select(DocumentFolder.id, DocumentFolder.user_id).where(
            DocumentFolder.is_shared.is_(True)
        )
        if user_id is not None:
            seed = seed.where(DocumentFolder.user_id == user_id)
        shared = seed.cte(recursive=True)
        return shared.union(
            select(DocumentFolder.id, DocumentFolder.user_id).join(
                shared,
                (DocumentFolder.parent_id == shared.c.id)
                & (DocumentFolder.user_id == shared.c.user_id),
            )
        )

    async def list_directory(
        self,
        user_id: int,
        folder_id: int | None,
        *,
        shared_root: bool,
    ) -> tuple[list[DocumentFolder], list[Document]]:
        folders = select(DocumentFolder).where(DocumentFolder.user_id == user_id)
        files = (
            select(Document)
            .options(selectinload(Document.user))
            .where(Document.user_id == user_id)
        )
        if shared_root:
            shared_ids = select(self._shared_folders(user_id).c.id)
            folders = folders.where(
                DocumentFolder.is_shared.is_(True),
                or_(
                    DocumentFolder.parent_id.is_(None),
                    DocumentFolder.parent_id.not_in(shared_ids),
                ),
            )
            files = files.where(
                Document.is_shared.is_(True),
                or_(
                    Document.folder_id.is_(None),
                    Document.folder_id.not_in(shared_ids),
                ),
            )
        else:
            folders = folders.where(DocumentFolder.parent_id == folder_id)
            files = files.where(Document.folder_id == folder_id)
        folder_rows = await self.db.scalars(
            folders.order_by(func.lower(DocumentFolder.name), DocumentFolder.id)
        )
        file_rows = await self.db.scalars(
            files.order_by(func.lower(Document.title), Document.id)
        )
        return list(folder_rows), list(file_rows)

    async def list_owners(
        self, current_user_id: int, *, shared_only: bool
    ) -> list[User]:
        stmt = select(User).where(User.id != current_user_id)
        if shared_only:
            shared_owners = union(
                select(DocumentFolder.user_id).where(
                    DocumentFolder.is_shared.is_(True)
                ),
                select(Document.user_id).where(Document.is_shared.is_(True)),
            )
            stmt = stmt.where(User.id.in_(shared_owners))
        return list(
            await self.db.scalars(stmt.order_by(func.lower(User.username), User.id))
        )
