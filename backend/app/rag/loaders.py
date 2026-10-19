from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError


class IngestionError(Exception):
    """A failure whose message is safe to show to the user."""


@dataclass(frozen=True)
class PageText:
    page: int  # 1-based
    text: str


def load_pdf_pages(path: Path) -> list[PageText]:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise IngestionError("Encrypted PDFs are not supported")
        pages = [
            PageText(i + 1, (p.extract_text() or "").strip()) for i, p in enumerate(reader.pages)
        ]
    except IngestionError:
        raise
    except (PyPdfError, ValueError, OSError) as exc:
        raise IngestionError("The file could not be read as a PDF") from exc
    return pages
