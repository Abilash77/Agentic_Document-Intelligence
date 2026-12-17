from __future__ import annotations

import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pypdf import PdfReader
from backend.app.paths import PROJECT_ROOT
from backend.app.provider_utils import OpenAI, resolve_embedding_model_name

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSION = 1536
MAX_UPLOAD_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_sha256(content: bytes | str) -> str:
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()


class DocumentParsingError(RuntimeError):
    pass


def parse_file_content(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    """
    Parses file bytes into structured pages/sections.
    Returns a list of dicts: {"page_number": int, "text": str, "section": str}
    """
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentParsingError(
            f"Unsupported file format '{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )

    if ext == ".pdf":
        return _parse_pdf(file_bytes, filename)
    elif ext == ".docx":
        return _parse_docx(file_bytes, filename)
    elif ext in {".md", ".markdown"}:
        return _parse_markdown(file_bytes, filename)
    else:
        return _parse_text(file_bytes, filename)


def _parse_docx(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    """Parses .docx paragraphs and tables into structured sections."""
    paragraphs: List[str] = []
    try:
        from docx import Document

        doc = Document(io.BytesIO(file_bytes))
        for para in doc.paragraphs:
            text = (para.text or "").strip()
            if text:
                paragraphs.append(text)
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    paragraphs.append(" | ".join(cells))
    except Exception as exc:
        # Clean-room ZIP + XML fallback if python-docx rejects benign formatting
        try:
            import zipfile
            import xml.etree.ElementTree as ET

            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for p_el in root.findall(".//w:p", ns):
                runs = [t.text for t in p_el.findall(".//w:t", ns) if t.text]
                line = "".join(runs).strip()
                if line:
                    paragraphs.append(line)
        except Exception:
            raise DocumentParsingError(f"Failed to parse DOCX '{filename}': {exc}") from exc

    if not paragraphs:
        raise DocumentParsingError(f"DOCX '{filename}' contained no extractable text.")

    pages: List[Dict[str, Any]] = []
    current: List[str] = []
    current_len = 0
    page_num = 1
    for p in paragraphs:
        current.append(p)
        current_len += len(p)
        if current_len >= 2000:
            pages.append({"page_number": page_num, "text": "\n\n".join(current), "section": f"Section {page_num}"})
            page_num += 1
            current = []
            current_len = 0
    if current:
        pages.append({"page_number": page_num, "text": "\n\n".join(current), "section": f"Section {page_num}"})
    return pages


def _parse_pdf(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    pages: List[Dict[str, Any]] = []
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        for index, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append({
                    "page_number": index,
                    "text": text,
                    "section": f"Page {index}",
                })
    except Exception as exc:
        try:
            import fitz
            doc = fitz.open(stream=file_bytes, filetype="pdf")
            for index in range(doc.page_count):
                text = (doc[index].get_text() or "").strip()
                if text:
                    pages.append({
                        "page_number": index + 1,
                        "text": text,
                        "section": f"Page {index + 1}",
                    })
        except Exception:
            raise DocumentParsingError(f"Failed to parse PDF '{filename}': {exc}") from exc

    if not pages:
        raise DocumentParsingError(f"PDF '{filename}' contained no extractable text.")
    return pages


def _parse_text(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    try:
        text = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = file_bytes.decode("latin-1", errors="replace")

    text = text.strip()
    if not text:
        raise DocumentParsingError(f"Text file '{filename}' is empty.")

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if len(paragraphs) > 20:
        pages: List[Dict[str, Any]] = []
        current_block: List[str] = []
        current_len = 0
        page_num = 1
        for p in paragraphs:
            current_block.append(p)
            current_len += len(p)
            if current_len >= 2000:
                pages.append({
                    "page_number": page_num,
                    "text": "\n\n".join(current_block),
                    "section": f"Section {page_num}",
                })
                page_num += 1
                current_block = []
                current_len = 0
        if current_block:
            pages.append({
                "page_number": page_num,
                "text": "\n\n".join(current_block),
                "section": f"Section {page_num}",
            })
        return pages

    return [{"page_number": 1, "text": text, "section": "Document Text"}]


def _parse_markdown(file_bytes: bytes, filename: str) -> List[Dict[str, Any]]:
    try:
        text = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = file_bytes.decode("latin-1", errors="replace")

    text = text.strip()
    if not text:
        raise DocumentParsingError(f"Markdown file '{filename}' is empty.")

    sections = re.split(r"(^#+\s+.*$)", text, flags=re.MULTILINE)
    pages: List[Dict[str, Any]] = []
    current_title = "Introduction"
    current_text = ""
    page_num = 1

    for part in sections:
        part = part.strip()
        if not part:
            continue
        if part.startswith("#"):
            if current_text.strip():
                pages.append({
                    "page_number": page_num,
                    "text": current_text.strip(),
                    "section": current_title,
                })
                page_num += 1
                current_text = ""
            current_title = part.lstrip("#").strip()
        else:
            current_text += "\n\n" + part

    if current_text.strip():
        pages.append({
            "page_number": page_num,
            "text": current_text.strip(),
            "section": current_title,
        })

    if not pages:
        pages.append({"page_number": 1, "text": text, "section": "Markdown Document"})

    return pages


def chunk_document_hierarchy(
    parsed_pages: List[Dict[str, Any]],
    document_id: str,
    filename: str,
    parent_chunk_size: int = 1200,
    parent_chunk_overlap: int = 150,
    child_chunk_size: int = 350,
    child_chunk_overlap: int = 50,
) -> Tuple[List[Dict[str, Any]], Dict[str, str], Dict[str, Dict[str, Any]]]:
    """
    Creates parent-child chunks from parsed pages.
    """
    child_records: List[Dict[str, Any]] = []
    parent_index: Dict[str, str] = {}
    child_index: Dict[str, Dict[str, Any]] = {}

    parent_idx = 0
    child_idx = 0

    for page in parsed_pages:
        page_num = page["page_number"]
        page_text = page["text"]
        section_title = page.get("section", f"Page {page_num}")

        start = 0
        while start < len(page_text):
            end = min(start + parent_chunk_size, len(page_text))
            parent_text = page_text[start:end].strip()

            if len(parent_text) > 30:
                parent_idx += 1
                parent_id = f"{document_id}_p{parent_idx}"
                parent_index[parent_id] = parent_text

                c_start = 0
                while c_start < len(parent_text):
                    c_end = min(c_start + child_chunk_size, len(parent_text))
                    child_text = parent_text[c_start:c_end].strip()

                    if len(child_text) > 20:
                        child_idx += 1
                        child_id = f"{parent_id}_c{child_idx}"
                        record_id = f"rec_{child_id}"
                        text_hash = compute_sha256(child_text)[:16]

                        metadata = {
                            "document_id": document_id,
                            "source_file": filename,
                            "source_chunk_id": child_id,
                            "parent_id": parent_id,
                            "page": page_num,
                            "section_title": section_title,
                            "content_type": "text",
                            "text_hash": text_hash,
                            "character_count": len(child_text),
                        }

                        child_record = {
                            "record_id": record_id,
                            "source_chunk_id": child_id,
                            "parent_id": parent_id,
                            "document_id": document_id,
                            "text": child_text,
                            "metadata": metadata,
                        }
                        child_records.append(child_record)

                        child_index[child_id] = {
                            "chunk_id": child_id,
                            "parent_id": parent_id,
                            "text": child_text,
                            "metadata": metadata,
                        }

                    if c_end >= len(parent_text):
                        break
                    c_start += child_chunk_size - child_chunk_overlap

            if end >= len(page_text):
                break
            start += parent_chunk_size - parent_chunk_overlap

    return child_records, parent_index, child_index


def embed_and_upsert_child_records(
    child_records: List[Dict[str, Any]],
    openai_client: OpenAI,
    vector_index: Any,
    namespace: str = "default",
    batch_size: int = 50,
) -> int:
    """
    Generates embeddings through the configured provider and upserts to the active vector store.
    """
    if openai_client is None:
        raise RuntimeError("LLM/Embedding client is not initialized.")
    if vector_index is None:
        raise RuntimeError("Vector store index is not initialized.")

    total_upserted = 0

    for i in range(0, len(child_records), batch_size):
        batch = child_records[i : i + batch_size]
        texts = [r["text"] for r in batch]

        model_name = resolve_embedding_model_name(EMBEDDING_MODEL)
        resp = openai_client.embeddings.create(model=model_name, input=texts)
        embeddings = [item.embedding for item in resp.data]

        vectors = []
        for record, embedding in zip(batch, embeddings):
            meta = dict(record["metadata"])
            meta["text"] = record["text"]
            meta["child_text"] = record["text"]
            vectors.append({
                "id": record["record_id"],
                "values": embedding,
                "metadata": meta,
            })

        vector_index.upsert(vectors=vectors, namespace=namespace)
        total_upserted += len(vectors)

    return total_upserted


def extract_document_graph_elements(
    parsed_pages: List[Dict[str, Any]],
    document_id: str,
    filename: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Extracts lightweight document/section/entity nodes and co-occurrence relationships
    for Kuzu GraphRAG storage without external API calls.
    """
    doc_node_id = f"docnode_{document_id}"
    entities: Dict[str, Dict[str, Any]] = {
        doc_node_id: {
            "id": doc_node_id,
            "name": filename,
            "kind": "document",
            "description": f"Uploaded document {filename}",
            "source_file": filename,
            "page": 1,
        }
    }
    relations: List[Dict[str, Any]] = []
    entity_pattern = re.compile(r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2})\b")
    skip_words = {"The", "This", "That", "These", "Those", "Section", "Page", "Introduction", "Summary"}

    for page in parsed_pages:
        page_num = int(page.get("page_number", 1))
        text = str(page.get("text", ""))
        found_names: List[str] = []
        for match in entity_pattern.findall(text):
            cleaned = match.strip()
            if cleaned in skip_words or len(cleaned) < 3:
                continue
            if cleaned not in found_names:
                found_names.append(cleaned)
            if len(found_names) >= 12:
                break

        page_ent_ids: List[str] = []
        for name in found_names:
            ent_id = f"ent_{compute_sha256(name.lower())[:12]}"
            page_ent_ids.append(ent_id)
            if ent_id not in entities:
                entities[ent_id] = {
                    "id": ent_id,
                    "name": name,
                    "kind": "concept",
                    "description": f"Extracted from {filename} (page {page_num})",
                    "source_file": filename,
                    "page": page_num,
                }
            relations.append(
                {
                    "source_id": ent_id,
                    "target_id": doc_node_id,
                    "relation": "MENTIONED_IN",
                    "evidence": text[:240],
                    "source_file": filename,
                    "page": page_num,
                }
            )

        for idx in range(len(page_ent_ids) - 1):
            relations.append(
                {
                    "source_id": page_ent_ids[idx],
                    "target_id": page_ent_ids[idx + 1],
                    "relation": "CO_OCCURS_WITH",
                    "evidence": text[:240],
                    "source_file": filename,
                    "page": page_num,
                }
            )

    return list(entities.values()), relations


class DocumentRegistry:
    """
    Tracks uploaded documents, chunk counts, and file metadata in artifacts/uploaded/registry.json.
    """

    def __init__(self, storage_dir: Optional[Path] = None):
        self.storage_dir = storage_dir or (PROJECT_ROOT / "artifacts" / "uploaded")
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.registry_file = self.storage_dir / "registry.json"
        self._data: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.registry_file.exists():
            try:
                return json.loads(self.registry_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"documents": {}}

    def _save(self) -> None:
        self.registry_file.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def register_document(
        self,
        document_id: str,
        filename: str,
        file_size: int,
        page_count: int,
        chunk_count: int,
        record_ids: List[str],
        parent_index: Dict[str, str],
        child_index: Dict[str, Dict[str, Any]],
        session_id: Optional[str] = None,
        content_hash: Optional[str] = None,
        entity_count: int = 0,
        status: str = "indexed",
    ) -> Dict[str, Any]:
        self._validate_doc_id(document_id)
        doc_dir = self.storage_dir / document_id
        doc_dir.mkdir(parents=True, exist_ok=True)

        (doc_dir / "parent_index.json").write_text(json.dumps(parent_index, indent=2), encoding="utf-8")
        (doc_dir / "child_index.json").write_text(json.dumps(child_index, indent=2), encoding="utf-8")
        (doc_dir / "record_ids.json").write_text(json.dumps(record_ids, indent=2), encoding="utf-8")

        existing = self._data.get("documents", {}).get(document_id, {})
        now = now_iso()
        info = {
            "document_id": document_id,
            "filename": filename,
            "file_size": file_size,
            "page_count": page_count,
            "chunk_count": chunk_count,
            "record_ids": record_ids,
            "session_id": session_id,
            "content_hash": content_hash,
            "entity_count": entity_count,
            "created_at": existing.get("created_at", now),
            "updated_at": now,
            "status": status,
            "error": None,
        }
        self._data["documents"][document_id] = info
        self._save()
        return info

    def set_document_status(
        self,
        document_id: str,
        filename: str,
        file_size: int,
        status: str,
        session_id: Optional[str] = None,
        content_hash: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._validate_doc_id(document_id)
        existing = self._data.get("documents", {}).get(document_id, {})
        now = now_iso()
        info = {
            "document_id": document_id,
            "filename": filename,
            "file_size": file_size,
            "page_count": existing.get("page_count", 0),
            "chunk_count": existing.get("chunk_count", 0),
            "record_ids": existing.get("record_ids", []),
            "session_id": session_id or existing.get("session_id"),
            "content_hash": content_hash or existing.get("content_hash"),
            "entity_count": existing.get("entity_count", 0),
            "created_at": existing.get("created_at", now),
            "updated_at": now,
            "status": status,
            "error": error,
        }
        self._data["documents"][document_id] = info
        self._save()
        return info

    def find_by_content_hash(self, content_hash: str, session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        for doc in self._data.get("documents", {}).values():
            if doc.get("content_hash") == content_hash and doc.get("status") == "indexed":
                if not session_id or doc.get("session_id") == session_id or not doc.get("session_id"):
                    return doc
        return None

    def _validate_doc_id(self, document_id: str) -> None:
        if not document_id or ".." in document_id or "/" in document_id or "\\" in document_id:
            raise ValueError(f"Invalid document identifier: '{document_id}'")

    def list_documents(self, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
        docs = list(self._data.get("documents", {}).values())
        if session_id:
            return [d for d in docs if d.get("session_id") == session_id or not d.get("session_id")]
        return docs

    def get_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        self._validate_doc_id(document_id)
        return self._data.get("documents", {}).get(document_id)

    def load_document_indexes(self, document_id: str) -> Tuple[Dict[str, str], Dict[str, Dict[str, Any]]]:
        self._validate_doc_id(document_id)
        doc_dir = self.storage_dir / document_id
        parent_file = doc_dir / "parent_index.json"
        child_file = doc_dir / "child_index.json"
        parents = json.loads(parent_file.read_text(encoding="utf-8")) if parent_file.exists() else {}
        children = json.loads(child_file.read_text(encoding="utf-8")) if child_file.exists() else {}
        return parents, children

    def remove_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        self._validate_doc_id(document_id)
        doc = self._data.get("documents", {}).pop(document_id, None)
        if doc:
            self._save()
            doc_dir = self.storage_dir / document_id
            if doc_dir.exists():
                for f in doc_dir.iterdir():
                    try:
                        f.unlink()
                    except Exception:
                        pass
                try:
                    doc_dir.rmdir()
                except Exception:
                    pass
        return doc
