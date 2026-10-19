from pathlib import Path
from uuid import uuid4

import anyio
from fastapi import UploadFile

from app.core.errors import AppError

PDF_MAGIC = b"%PDF-"
_CHUNK = 1024 * 1024


async def save_pdf(upload: UploadFile, upload_dir: str, max_bytes: int) -> tuple[str, int]:
    """Stream the upload to a server-named file, enforcing PDF signature and size cap."""
    head = await upload.read(len(PDF_MAGIC))
    if head != PDF_MAGIC:
        raise AppError(400, "invalid_pdf", "File is not a valid PDF")

    directory = anyio.Path(upload_dir)
    await directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid4().hex}.pdf"
    size = len(head)
    try:
        async with await anyio.open_file(path, "wb") as out:
            await out.write(head)
            while chunk := await upload.read(_CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise AppError(
                        413,
                        "file_too_large",
                        f"File exceeds the {max_bytes // (1024 * 1024)} MB limit",
                    )
                await out.write(chunk)
    except BaseException:
        await path.unlink(missing_ok=True)
        raise
    return str(path), size


async def delete_file(path: str) -> None:
    await anyio.Path(Path(path)).unlink(missing_ok=True)
