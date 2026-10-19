from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.loaders import PageText


@dataclass(frozen=True)
class Chunk:
    page: int
    chunk_index: int  # position within the whole document
    text: str


def split_pages(pages: list[PageText], chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    chunks: list[Chunk] = []
    for page in pages:
        if not page.text:
            continue
        for text in splitter.split_text(page.text):
            chunks.append(Chunk(page=page.page, chunk_index=len(chunks), text=text))
    return chunks
