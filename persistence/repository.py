"""Small persistence operations shared by future API routes.

These functions accept a caller-owned SQLAlchemy session so transaction
boundaries remain explicit and can be tested without a live Neon instance.
"""
import hashlib

from sqlalchemy import func, select, text as sql_text
from sqlalchemy.orm import Session

from persistence.models import Analysis, Document, Keyword


def content_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _lock_content_digest(session: Session, digest: str) -> None:
    """Serialize same-content inserts across PostgreSQL workers until commit."""
    if session.get_bind().dialect.name == "postgresql":
        key = int.from_bytes(
            hashlib.sha256(("document:" + digest).encode("ascii")).digest()[:8],
            byteorder="big",
            signed=True,
        )
        session.execute(sql_text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": key})


def _lock_document(session: Session, document_id: int) -> Document:
    """Serialize version allocation and restoration for one document."""
    document = session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None:
        raise ValueError("Document disappeared while allocating an analysis version.")
    return document


def save_analysis(
    session: Session,
    *,
    text: str,
    method: str,
    top_n: int,
    diversity: float,
    keywords: list[dict],
    processing_time_ms: int | None = None,
    title: str = "Untitled document",
    source_type: str = "text",
    source_url: str | None = None,
    results: dict | None = None,
) -> Analysis:
    """Persist one document, analysis and its ranked keyword rows."""
    digest = content_digest(text)
    _lock_content_digest(session, digest)
    document = session.scalar(
        select(Document).where(Document.content_hash == digest)
        .order_by(Document.id.asc()).limit(1).with_for_update()
    )
    if document is None:
        document = Document(
            title=title,
            source_type=source_type,
            source_url=source_url,
            content=text,
            content_hash=digest,
        )
        session.add(document)
        session.flush()
    else:
        # Preserve original document identity and source metadata.
        if title and document.title == "Untitled document":
            document.title = title
    document = _lock_document(session, document.id)
    version = session.scalar(
        select(func.max(Analysis.version_number)).where(Analysis.document_id == document.id)
    ) or 0
    next_version = int(version) + 1
    result_payload = dict(results or {})
    result_payload["analysis_version"] = next_version
    analysis = Analysis(
        document=document,
        version_number=next_version,
        method=method,
        top_n=top_n,
        diversity=diversity,
        processing_time_ms=processing_time_ms,
        results_json=result_payload,
    )
    for rank, item in enumerate(keywords, start=1):
        term = str(item["keyword"]).strip()
        if not term:
            continue
        normalized = term.casefold()
        analysis.keywords.append(Keyword(
            keyword=term,
            normalized_keyword=normalized,
            score=float(item["score"]),
            rank=rank,
        ))
    session.add(analysis)
    session.flush()
    return analysis


def get_analysis(session: Session, analysis_id: int) -> Analysis | None:
    return session.scalar(
        select(Analysis).where(Analysis.id == analysis_id)
    )


def list_recent_analyses(session: Session, limit: int = 20) -> list[Analysis]:
    safe_limit = max(1, min(int(limit), 100))
    return list(session.scalars(
        select(Analysis).order_by(Analysis.version_number.desc(), Analysis.id.desc()).limit(safe_limit)
    ))


def serialize_analysis(analysis: Analysis) -> dict:
    """Convert a persisted analysis into a stable API response."""
    document = analysis.document
    return {
        "id": analysis.id,
        "analysis_id": analysis.id,
        "document_id": analysis.document_id,
        "analysis_version": analysis.version_number,
        "version_number": analysis.version_number,
        "title": document.title if document else "Deleted document",
        "source_type": document.source_type if document else None,
        "source_url": document.source_url if document else None,
        "character_count": len(document.content or "") if document else None,
        "method": analysis.method,
        "top_n": analysis.top_n,
        "diversity": analysis.diversity,
        "processing_time_ms": analysis.processing_time_ms,
        "status": analysis.status,
        "results": analysis.results_json or {},
        "keywords": [
            {"keyword": item.keyword, "score": item.score, "rank": item.rank}
            for item in analysis.keywords
        ],
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
    }


def list_documents(session: Session, limit: int = 50) -> list[Document]:
    safe_limit = max(1, min(int(limit), 100))
    return list(session.scalars(
        select(Document).order_by(Document.created_at.desc(), Document.id.desc()).limit(safe_limit)
    ))


def get_document(session: Session, document_id: int) -> Document | None:
    return session.get(Document, document_id)


def list_document_analyses(session: Session, document_id: int) -> list[Analysis]:
    return list(session.scalars(
        select(Analysis).where(Analysis.document_id == document_id)
        .order_by(Analysis.created_at.desc(), Analysis.id.desc())
    ))



def save_document(
    session: Session, *, title: str, source_type: str, content: str,
    source_url: str | None = None, metadata: dict | None = None,
) -> tuple[Document, bool]:
    """Create a document once per content digest; return (document, created)."""
    digest = content_digest(content)
    _lock_content_digest(session, digest)
    existing = session.scalar(
        select(Document).where(Document.content_hash == digest)
        .order_by(Document.id.asc()).limit(1).with_for_update()
    )
    if existing is not None:
        return existing, False
    document = Document(
        title=title[:255], source_type=source_type, source_url=source_url,
        content=content, content_hash=digest, metadata_json=metadata or {},
    )
    session.add(document)
    session.flush()
    return document, True


def serialize_document(document: Document, *, include_content: bool = False) -> dict:
    """Serialize document metadata without exposing full text by default."""
    payload = {
        "document_id": document.id,
        "title": document.title,
        "source_type": document.source_type,
        "source_url": document.source_url,
        "content_hash": document.content_hash,
        "character_count": len(document.content or ""),
        "metadata": document.metadata_json or {},
        "created_at": document.created_at.isoformat() if document.created_at else None,
    }
    if include_content:
        payload["text"] = document.content
    return payload
