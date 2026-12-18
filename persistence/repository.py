"""Small persistence operations shared by future API routes.

These functions accept a caller-owned SQLAlchemy session so transaction
boundaries remain explicit and can be tested without a live Neon instance.
"""
import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from persistence.models import Analysis, Document, Keyword


def content_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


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
    document = Document(
        title=title,
        source_type=source_type,
        source_url=source_url,
        content=text,
        content_hash=content_digest(text),
    )
    analysis = Analysis(
        document=document,
        method=method,
        top_n=top_n,
        diversity=diversity,
        processing_time_ms=processing_time_ms,
        results_json=results or {},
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
        select(Analysis).order_by(Analysis.created_at.desc(), Analysis.id.desc()).limit(safe_limit)
    ))
