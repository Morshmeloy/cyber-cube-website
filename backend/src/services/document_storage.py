import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from src.core.config import settings

_STORAGE_DIR = Path(settings.DOCUMENTS_STORAGE_DIR)
MAX_DOCUMENT_BYTES = 9 * 1024 * 1024
PREVIEWABLE_CONTENT_TYPES = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/webp",
        "image/gif",
    }
)


def detect_preview_type(header: bytes) -> str:
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


async def save_uploaded_file(upload: UploadFile) -> tuple[str, int, str]:
    _STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    stored_filename = uuid.uuid4().hex
    destination = get_file_path(stored_filename)
    size = 0
    header = await upload.read(16)
    try:
        with destination.open("xb") as out_file:
            chunk = header
            while chunk:
                size += len(chunk)
                if size > MAX_DOCUMENT_BYTES:
                    raise HTTPException(
                        status_code=413, detail="Размер файла превышает 9 МиБ"
                    )
                out_file.write(chunk)
                chunk = await upload.read(1024 * 1024)
    except FileExistsError:
        raise
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return stored_filename, size, detect_preview_type(header)


def get_file_path(stored_filename: str) -> Path:
    return _STORAGE_DIR / stored_filename
