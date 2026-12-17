from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from ..core.database import Base


class DocumentFolder(Base):
    __tablename__ = "document_folders"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_document_folders_user_id_id"),
        ForeignKeyConstraint(
            ["user_id", "parent_id"],
            ["document_folders.user_id", "document_folders.id"],
            name="fk_document_folders_owner_parent",
        ),
        Index("ix_document_folders_user_parent", "user_id", "parent_id"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    parent_id = Column(Integer, nullable=True)
    name = Column(String(200), nullable=False)
    is_shared = Column(Boolean, server_default=false(), nullable=False)
    blocks_sharing = Column(Boolean, server_default=false(), nullable=False)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "folder_id"],
            ["document_folders.user_id", "document_folders.id"],
            name="fk_documents_owner_folder",
        ),
        Index("ix_documents_user_folder", "user_id", "folder_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    folder_id = Column(Integer, nullable=True)
    is_shared = Column(Boolean, server_default=false(), nullable=False)
    title = Column(String(200), nullable=False)
    stored_filename = Column(String(255), unique=True, nullable=False)
    original_filename = Column(String(255), nullable=False)
    content_type = Column(String(127), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User")
