"""Turn an uploaded file into chunks that remember their file and page."""
import hashlib
import io
from bisect import bisect_right
from pathlib import PurePath

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from src.core import config
from src.core.tracking import note, stage
from src.db import get_store
from src.llms import gemini
from src.rag.hybrid import normalize


def extract_pages(data: bytes, filename: str) -> tuple[list[str], bool]:
    """Return page texts, and whether page numbers mean anything for this file."""
    name = filename.lower()
    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            return [page.extract_text() or "" for page in reader.pages], True
        except Exception as exc:
            raise ValueError("This PDF could not be read. It may be damaged or password protected.") from exc
    if name.endswith((".txt", ".md")):
        try:
            return [data.decode("utf-8-sig")], False
        except UnicodeDecodeError:
            return [data.decode("cp1252", errors="replace")], False
    raise ValueError("Unsupported file type. Upload a PDF, TXT or MD file.")


def chunk_pages(pages: list[str], paged: bool) -> list[dict]:
    """Split the whole text, so chunks can span pages, then map each one to its first page."""
    starts, offset = [], 0
    for page in pages:
        starts.append(offset)
        offset += len(page) + 1
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP, add_start_index=True
    )
    return [
        {
            "text": doc.page_content,
            "page": bisect_right(starts, doc.metadata["start_index"]) if paged else None,
        }
        for doc in splitter.create_documents(["\n".join(pages)])
    ]


def process_upload(data: bytes, filename: str, session_id: str, description: str = "") -> dict:
    store = get_store()
    name = PurePath(filename.replace("\\", "/")).name[:200] or "document"
    doc_id = hashlib.sha256(data).hexdigest()[:20]
    existing = store.list_documents(session_id)
    note(session_id=session_id)
    for doc in existing:
        if doc["doc_id"] == doc_id:
            return {**doc, "already_indexed": True}

    with stage("extract"):
        pages, paged = extract_pages(data, name)
        # NUL bytes appear in some PDFs and carry no text.
        chunks = chunk_pages([p.replace("\x00", "") for p in pages], paged)
    if not chunks:
        raise ValueError("No text found in this file. Scanned PDFs need OCR first.")
    used = sum(d["chunks"] for d in existing)
    if used + len(chunks) > config.MAX_CHUNKS_PER_SESSION:
        raise ValueError(
            f"This session can hold {config.MAX_CHUNKS_PER_SESSION} text chunks. It has {used} "
            f"and this file needs {len(chunks)}. Upload a smaller file or start a new session."
        )

    vectors = normalize(gemini.embed_documents([c["text"] for c in chunks]))
    document = {
        "doc_id": doc_id, "name": name, "description": description[:500],
        "chunks": len(chunks), "pages": len(pages) if paged else None,
    }
    with stage("store"):
        store.add_document(session_id, document, chunks, vectors)
    return {**document, "already_indexed": False}
