"""PDF -> page-aware chunks -> embeddings -> Supabase.

Design decisions
* Chunks never cross a page boundary, so every citation maps to ONE exact page.
* Splitting prefers paragraph > line > sentence > word boundaries (recursive splitter).
* Large files are processed page-by-page and embedded/inserted in batches, with progress
  written back to `documents.pages_processed` so the UI can show a progress bar.
"""
import logging
import re
from dataclasses import dataclass

import pymupdf as fitz

from .. import llm
from ..config import get_settings
from ..db import BUCKET, get_db, log_event

log = logging.getLogger(__name__)

_SEPARATORS = ["\n\n", "\n", ". ", " "]


@dataclass
class Chunk:
    page_number: int
    chunk_index: int
    content: str


def clean_text(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"-\n(?=[a-z])", "", text)      # re-join hyphenated line breaks
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split(text: str, size: int, seps: list[str]) -> list[str]:
    if len(text) <= size:
        return [text]
    if not seps:  # hard cut as last resort
        return [text[i : i + size] for i in range(0, len(text), size)]
    sep, rest = seps[0], seps[1:]
    parts = text.split(sep)
    out, buf = [], ""
    for p in parts:
        piece = p if not buf else buf + sep + p
        if len(piece) <= size:
            buf = piece
            continue
        if buf:
            out.append(buf)
        if len(p) > size:
            out.extend(_split(p, size, rest))
            buf = ""
        else:
            buf = p
    if buf:
        out.append(buf)
    return out


def chunk_page(text: str, page_number: int, size: int, overlap: int, start_index: int = 0) -> list[Chunk]:
    text = clean_text(text)
    if len(text) < 30:  # blank / page-number-only pages
        return []
    pieces = _split(text, size - overlap, _SEPARATORS)
    chunks: list[Chunk] = []
    for i, piece in enumerate(pieces):
        if i > 0 and overlap:  # carry the tail of the previous piece for context continuity
            tail = pieces[i - 1][-overlap:]
            cut = tail.find(" ")
            piece = (tail[cut + 1 :] if cut != -1 else tail) + " " + piece
        chunks.append(Chunk(page_number, start_index + i, piece.strip()))
    return chunks


def chunk_pdf(pdf_bytes: bytes, size: int = 1200, overlap: int = 200) -> tuple[int, list[Chunk]]:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    all_chunks: list[Chunk] = []
    for page in doc:
        all_chunks.extend(chunk_page(page.get_text("text"), page.number + 1, size, overlap, len(all_chunks)))
    return doc.page_count, all_chunks


def ingest_document(document_id: str, user_id: str, title: str, pdf_bytes: bytes) -> None:
    """Runs as a FastAPI background task."""
    s = get_settings()
    db = get_db()
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page_count = doc.page_count
        db.table("documents").update({"page_count": page_count}).eq("id", document_id).execute()

        pending: list[Chunk] = []
        total_chunks = 0
        chunk_idx = 0

        def flush(pages_done: int) -> None:
            nonlocal pending, total_chunks
            if pending:
                # Title + page prefix gives the embedding document-level context.
                texts = [f"{title} (page {c.page_number})\n{c.content}" for c in pending]
                vectors = llm.embed(texts, "RETRIEVAL_DOCUMENT")
                rows = [
                    {
                        "document_id": document_id,
                        "user_id": user_id,
                        "page_number": c.page_number,
                        "chunk_index": c.chunk_index,
                        "content": c.content,
                        "embedding": v,
                    }
                    for c, v in zip(pending, vectors)
                ]
                db.table("chunks").insert(rows).execute()
                total_chunks += len(rows)
                pending = []
            db.table("documents").update(
                {"pages_processed": pages_done, "chunk_count": total_chunks}
            ).eq("id", document_id).execute()

        for page in doc:
            new = chunk_page(page.get_text("text"), page.number + 1, s.chunk_size, s.chunk_overlap, chunk_idx)
            chunk_idx += len(new)
            pending.extend(new)
            if len(pending) >= s.embed_batch:
                flush(page.number + 1)
        flush(page_count)

        if total_chunks == 0:
            raise ValueError(
                "No selectable text found. This looks like a scanned/image PDF - run OCR on it first."
            )

        db.table("documents").update({"status": "ready"}).eq("id", document_id).execute()
        log_event(user_id, "document_uploaded", title, {"document_id": document_id, "pages": page_count})
    except Exception as e:  # noqa: BLE001
        log.exception("Ingestion failed for %s", document_id)
        db.table("chunks").delete().eq("document_id", document_id).execute()
        db.table("documents").update({"status": "failed", "error": str(e)[:500]}).eq("id", document_id).execute()


def upload_original(user_id: str, document_id: str, filename: str, pdf_bytes: bytes) -> str:
    path = f"{user_id}/{document_id}/{re.sub(r'[^A-Za-z0-9._-]', '_', filename)}"
    get_db().storage.from_(BUCKET).upload(path, pdf_bytes, {"content-type": "application/pdf"})
    return path
