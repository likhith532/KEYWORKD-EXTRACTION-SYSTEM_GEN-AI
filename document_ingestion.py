"""Safe, bounded extraction of text from supported research documents."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_EXTRACTED_CHARS = 50_000
ALLOWED_EXTENSIONS = {".txt", ".pdf", ".docx"}


class DocumentIngestionError(ValueError):
    """A document cannot be accepted or its text cannot be extracted."""


def normalize_text(value: str) -> str:
    value = value.replace("\x00", " ")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[\t\f\v ]+", " ", line).strip() for line in value.split("\n")]
    cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(cleaned) > MAX_EXTRACTED_CHARS:
        raise DocumentIngestionError(
            f"Extracted text exceeds the {MAX_EXTRACTED_CHARS:,} character limit."
        )
    if len(cleaned) < 10:
        raise DocumentIngestionError("The document contains too little readable text.")
    return cleaned


def extract_document(filename: str, payload: bytes) -> tuple[str, str, dict]:
    """Return normalized text, source type and safe extraction metadata."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise DocumentIngestionError("Unsupported file type. Upload a TXT, PDF or DOCX file.")
    if not payload:
        raise DocumentIngestionError("The uploaded file is empty.")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise DocumentIngestionError("File exceeds the 2 MB upload limit.")

    try:
        if suffix == ".txt":
            text = payload.decode("utf-8-sig")
            pages = None
        elif suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(payload), strict=True)
            if reader.is_encrypted:
                raise DocumentIngestionError("Password-protected PDFs are not supported.")
            if len(reader.pages) > 100:
                raise DocumentIngestionError("PDF exceeds the 100-page processing limit.")
            pages = len(reader.pages)
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            # DOCX is a ZIP container: cap expanded size and member count to
            # avoid small compressed uploads expanding into excessive memory.
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                members = archive.infolist()
                if len(members) > 500 or sum(item.file_size for item in members) > 20 * 1024 * 1024:
                    raise DocumentIngestionError("DOCX expands beyond the safe processing limit.")
                if "word/document.xml" not in archive.namelist():
                    raise DocumentIngestionError("The DOCX file is missing its document content.")
            from docx import Document as DocxDocument
            document = DocxDocument(io.BytesIO(payload))
            paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
            for table in document.tables:
                for row in table.rows:
                    paragraphs.append(" | ".join(cell.text for cell in row.cells))
            pages = None
            text = "\n".join(paragraphs)
    except DocumentIngestionError:
        raise
    except UnicodeDecodeError as exc:
        raise DocumentIngestionError("TXT files must use UTF-8 encoding.") from exc
    except Exception as exc:
        raise DocumentIngestionError("The file is invalid, corrupted or could not be parsed.") from exc

    normalized = normalize_text(text)
    return normalized, suffix[1:], {
        "original_filename": Path(filename).name[:255],
        "file_size_bytes": len(payload),
        "extracted_character_count": len(normalized),
        "page_count": pages,
        "preprocessing": "whitespace_normalization_v1",
    }
