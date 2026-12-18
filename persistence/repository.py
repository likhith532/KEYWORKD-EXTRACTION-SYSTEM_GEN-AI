"""Transactional repository operations for persistent NLP analytics."""
import hashlib
import math

from sqlalchemy import select, delete
from sqlalchemy.orm import Session, selectinload

from persistence.models import (
    Analysis, Collection, CollectionDocument, Document, IntelligenceResult, Keyword,
)


def content_digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def save_analysis(session: Session, *, text: str, method: str, top_n: int,
                  diversity: float, keywords: list[dict],
                  processing_time_ms: int | None = None,
                  title: str = "Untitled document", source_type: str = "text",
                  source_url: str | None = None, results: dict | None = None,
                  intelligence: dict | None = None) -> Analysis:
    if not isinstance(text, str) or len(text.strip()) < 10 or len(text) > 50_000:
        raise ValueError("Document text must contain 1–50,000 characters.")
    if method not in {"keybert", "yake", "rake", "ensemble", "comparison"}:
        raise ValueError("Unsupported analysis method.")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= 50:
        raise ValueError("top_n must be between 1 and 50.")
    if not math.isfinite(float(diversity)) or not 0 <= float(diversity) <= 1:
        raise ValueError("diversity must be between 0 and 1.")
    if not isinstance(keywords, list):
        raise ValueError("keywords must be a list.")

    document = Document(title=(title or "Untitled document")[:255],
        source_type=(source_type or "text")[:30], source_url=source_url,
        content=text, content_hash=content_digest(text))
    analysis = Analysis(document=document, method=method, top_n=top_n,
        diversity=float(diversity), processing_time_ms=processing_time_ms,
        results_json=results or {})
    seen = set()
    for rank, item in enumerate(keywords, start=1):
        if not isinstance(item, dict) or not isinstance(item.get("keyword"), str):
            raise ValueError("Each keyword must contain a string keyword.")
        term = item["keyword"].strip()
        if not term:
            continue
        score = float(item.get("score", 0))
        if not math.isfinite(score):
            raise ValueError("Keyword scores must be finite.")
        normalized = term.casefold()[:500]
        if normalized in seen:
            continue
        seen.add(normalized)
        analysis.keywords.append(Keyword(keyword=term[:500], normalized_keyword=normalized,
            score=score, rank=len(analysis.keywords) + 1))
    if intelligence:
        kind = intelligence.get("kind")
        payload = intelligence.get("payload")
        if not isinstance(kind, str) or not isinstance(payload, dict):
            raise ValueError("Invalid intelligence result.")
        analysis.intelligence_results.append(IntelligenceResult(
            kind=kind[:40], version="1", payload=payload))
    session.add(analysis)
    session.flush()
    return analysis


def get_analysis(session: Session, analysis_id: int) -> Analysis | None:
    statement = select(Analysis).options(
        selectinload(Analysis.document), selectinload(Analysis.keywords),
        selectinload(Analysis.intelligence_results)
    ).where(Analysis.id == analysis_id)
    return session.scalar(statement)


def list_recent_analyses(session: Session, limit: int = 20,
                         method: str | None = None, query: str = "") -> list[Analysis]:
    safe_limit = max(1, min(int(limit), 100))
    statement = select(Analysis).options(
        selectinload(Analysis.document), selectinload(Analysis.keywords)
    ).order_by(Analysis.created_at.desc(), Analysis.id.desc()).limit(safe_limit)
    if method:
        if method not in {"keybert", "yake", "rake", "ensemble", "comparison"}:
            return []
        statement = statement.where(Analysis.method == method)
    if query:
        statement = statement.join(Document, Analysis.document_id == Document.id).where(
            Document.title.ilike(f"%{query[:120]}%"))
    return list(session.scalars(statement).unique())


def delete_analysis(session: Session, analysis_id: int) -> bool:
    record = session.get(Analysis, analysis_id)
    if record is None:
        return False
    session.delete(record)
    return True


def create_collection(session: Session, name: str, description: str | None = None) -> dict:
    item = Collection(name=name, description=description)
    session.add(item)
    session.flush()
    return {"id": item.id, "name": item.name, "description": item.description,
            "document_count": 0, "created_at": item.created_at.isoformat() if item.created_at else None}


def list_collections(session: Session) -> list[dict]:
    items = session.scalars(select(Collection).options(
        selectinload(Collection.document_links)).order_by(Collection.created_at.desc())).unique()
    return [{"id": item.id, "name": item.name, "description": item.description,
             "document_count": len(item.document_links),
             "created_at": item.created_at.isoformat() if item.created_at else None}
            for item in items]


def add_document_to_collection(session: Session, collection_id: int, document_id: int) -> str | None:
    collection = session.get(Collection, collection_id)
    if collection is None:
        return "collection_missing"
    document = session.get(Document, document_id)
    if document is None:
        return "document_missing"
    existing = session.get(CollectionDocument, (collection_id, document_id))
    if existing is None:
        session.add(CollectionDocument(collection_id=collection_id, document_id=document_id))
    return None


def remove_document_from_collection(session: Session, collection_id: int, document_id: int) -> bool:
    link = session.get(CollectionDocument, (collection_id, document_id))
    if link is None:
        return False
    session.delete(link)
    session.flush()
    return True


def delete_collection(session: Session, collection_id: int) -> bool:
    item = session.get(Collection, collection_id)
    if item is None:
        return False
    session.delete(item)
    return True
