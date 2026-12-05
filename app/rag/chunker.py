"""Deterministic Markdown document chunker with overlap and stable chunk IDs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DocumentChunk:
    """Single indexed passage extracted from a knowledge base Markdown file."""

    chunk_id: str
    doc_id: str
    title: str
    text: str
    char_count: int


def _extract_title(markdown_text: str, fallback: str) -> str:
    for line in markdown_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback


def chunk_markdown_text(
    doc_id: str,
    markdown_text: str,
    max_chars: int = 480,
    overlap_chars: int = 80,
) -> list[DocumentChunk]:
    """Split a Markdown document into overlapping passages keeping headings and sentences intact."""
    title = _extract_title(markdown_text, doc_id)
    paragraphs = [p.strip() for p in markdown_text.strip().split("\n\n") if p.strip()]

    raw_chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                raw_chunks.append(current.strip())
                current = ""
            start = 0
            step = max(1, max_chars - overlap_chars)
            while start < len(para):
                piece = para[start : start + max_chars].strip()
                if piece:
                    raw_chunks.append(piece)
                start += step
            continue

        candidate = f"{current}\n\n{para}".strip() if current else para
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                raw_chunks.append(current.strip())
                tail = current[-overlap_chars:].strip()
                current = f"{tail}\n\n{para}".strip() if tail and len(tail) + len(para) + 2 <= max_chars else para
            else:
                current = para

    if current.strip():
        raw_chunks.append(current.strip())

    return [
        DocumentChunk(
            chunk_id=f"{doc_id}#c{idx:02d}",
            doc_id=doc_id,
            title=title,
            text=text,
            char_count=len(text),
        )
        for idx, text in enumerate(raw_chunks, start=1)
    ]


def load_and_chunk_directory(
    directory: Path,
    max_chars: int = 480,
    overlap_chars: int = 80,
) -> list[DocumentChunk]:
    """Load all *.md files in sorted order and produce deterministic DocumentChunks."""
    chunks: list[DocumentChunk] = []
    for md_path in sorted(directory.glob("*.md")):
        doc_id = md_path.stem
        content = md_path.read_text(encoding="utf-8")
        chunks.extend(chunk_markdown_text(doc_id, content, max_chars=max_chars, overlap_chars=overlap_chars))
    return chunks
