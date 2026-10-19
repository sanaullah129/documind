from collections.abc import Callable
from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.rag.loaders import IngestionError, PageText, load_pdf_pages
from app.rag.splitter import split_pages


def test_load_pdf_pages_extracts_text_per_page(
    tmp_path: Path, make_pdf: Callable[[list[str]], bytes]
) -> None:
    path = tmp_path / "a.pdf"
    path.write_bytes(make_pdf(["first page text", "second page text"]))
    pages = load_pdf_pages(path)
    assert [p.page for p in pages] == [1, 2]
    assert "first page" in pages[0].text
    assert "second page" in pages[1].text


def test_load_pdf_pages_rejects_corrupt_file(tmp_path: Path) -> None:
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"%PDF-1.4 this is not really a pdf")
    with pytest.raises(IngestionError, match="could not be read"):
        load_pdf_pages(path)


def test_load_pdf_pages_rejects_encrypted_file(
    tmp_path: Path, make_pdf: Callable[[list[str]], bytes]
) -> None:
    source = tmp_path / "plain.pdf"
    source.write_bytes(make_pdf(["secret"]))
    writer = PdfWriter(clone_from=source)
    writer.encrypt("pw")
    path = tmp_path / "locked.pdf"
    with path.open("wb") as f:
        writer.write(f)
    with pytest.raises(IngestionError, match="Encrypted"):
        load_pdf_pages(path)


def test_split_pages_keeps_page_numbers_and_global_index() -> None:
    pages = [PageText(1, "alpha " * 100), PageText(2, ""), PageText(3, "beta " * 100)]
    chunks = split_pages(pages, chunk_size=100, chunk_overlap=10)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert {c.page for c in chunks} == {1, 3}
    assert all(len(c.text) <= 100 for c in chunks)


def test_split_pages_empty_input() -> None:
    assert split_pages([], 100, 10) == []
    assert split_pages([PageText(1, "")], 100, 10) == []
