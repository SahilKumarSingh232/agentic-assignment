import hashlib
import os
import re
from pathlib import Path

import httpx

from app.db import all_chunks, save_chunks

OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")


def _clean(text):
    return re.sub(r"\s+", " ", text).strip()


def _paragraphs_with_heading(text, fallback="Document"):
    heading = fallback
    blocks = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            heading = line.lstrip("# ").strip() or heading
        elif len(line) < 100 and line.isupper():
            heading = line.title()
        else:
            blocks.append((heading, line))
    return blocks


def extract(path: Path):
    ext = path.suffix.lower()
    out = []
    if ext == ".pdf":
        import fitz
        with fitz.open(path) as pdf:
            for i, page in enumerate(pdf, start=1):
                text = page.get_text("text")
                if text.strip():
                    out.append((f"Page {i}", text))
    elif ext == ".docx":
        from docx import Document
        doc = Document(path)
        heading, blocks = "Document", []
        for p in doc.paragraphs:
            text = p.text.strip()
            if not text:
                continue
            if p.style and p.style.name.lower().startswith("heading"):
                heading = text
            else:
                blocks.append((heading, text))
        out = blocks
    elif ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(path)
        for i, slide in enumerate(prs.slides, start=1):
            pieces = [shape.text.strip() for shape in slide.shapes if getattr(shape, "has_text_frame", False) and shape.text.strip()]
            if pieces:
                out.append((f"Slide {i}", "\n".join(pieces)))
    elif ext in {".txt", ".md"}:
        out = _paragraphs_with_heading(path.read_text(encoding="utf-8", errors="replace"), path.stem)
    else:
        raise ValueError("Supported formats: PDF, DOCX, PPTX, TXT, and MD.")
    return out


def _split(text, size=1150, overlap=140):
    text = _clean(text)
    if len(text) <= size:
        return [text] if text else []
    pieces, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        pieces.append(text[start:end].strip())
        if end == len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def _embed_batch(texts):
    with httpx.Client(timeout=180) as client:
        response = client.post(f"{OLLAMA}/api/embed", json={"model": EMBED_MODEL, "input": texts})
        response.raise_for_status()
        return response.json()["embeddings"]


def ingest(path: Path):
    source = path.name
    prepared = []
    for locator, raw in extract(path):
        for part_index, part in enumerate(_split(raw)):
            key = hashlib.sha256(f"{source}|{locator}|{part_index}|{part}".encode()).hexdigest()[:20]
            prepared.append({"id": key, "source": source, "locator": locator, "text": part})
    if not prepared:
        raise ValueError("No readable text was found in this file.")
    for i in range(0, len(prepared), 24):
        batch = prepared[i:i + 24]
        vectors = _embed_batch([r["text"] for r in batch])
        for row, vector in zip(batch, vectors):
            row["embedding"] = vector
        save_chunks(batch)
    return {"source": source, "passages": len(prepared)}


def _cosine(a, b):
    import math
    denom = math.sqrt(sum(x*x for x in a)) * math.sqrt(sum(x*x for x in b))
    return sum(x*y for x, y in zip(a, b)) / denom if denom else 0.0


def retrieve(query, limit=8):
    if not query.strip():
        return []
    chunks = all_chunks()
    if not chunks:
        return []
    q = _embed_batch([query])[0]
    ranked = sorted(chunks, key=lambda row: _cosine(q, row["embedding"]), reverse=True)[:limit]
    for row in ranked:
        row["score"] = round(_cosine(q, row["embedding"]), 4)
    return ranked
