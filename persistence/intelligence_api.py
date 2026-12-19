"""Persistent version history and cross-document research intelligence APIs."""
import os
from collections import Counter

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select

intelligence_bp = Blueprint("intelligence", __name__)


def _disabled():
    return not os.getenv("DATABASE_URL", "").strip()


def _error(message, status):
    return jsonify({"success": False, "error": message}), status


@intelligence_bp.get("/api/documents/<int:document_id>/versions")
def document_versions(document_id):
    if _disabled():
        return _error("Persistent storage is not configured.", 503)
    try:
        from persistence.database import session_scope
        from persistence.models import Analysis, Document
        from persistence.repository import serialize_analysis
        with session_scope() as session:
            if session.get(Document, document_id) is None:
                return _error("Document not found.", 404)
            rows = session.scalars(
                select(Analysis).where(Analysis.document_id == document_id)
                .order_by(Analysis.version_number.desc(), Analysis.id.desc())
            ).all()
            return jsonify({"success": True, "document_id": document_id,
                            "versions": [serialize_analysis(row) for row in rows]})
    except Exception:
        return _error("Version history is temporarily unavailable.", 503)


@intelligence_bp.get("/api/documents/<int:document_id>/versions/compare")
def compare_document_versions(document_id):
    if _disabled():
        return _error("Persistent storage is not configured.", 503)
    try:
        older_id = int(request.args.get("from", ""))
        newer_id = int(request.args.get("to", ""))
        if older_id == newer_id:
            return _error("Choose two different analysis versions.", 400)
    except (TypeError, ValueError):
        return _error("Both from and to analysis IDs are required integers.", 400)
    try:
        from persistence.database import session_scope
        from persistence.models import Analysis
        with session_scope() as session:
            older = session.get(Analysis, older_id)
            newer = session.get(Analysis, newer_id)
            if not older or not newer or older.document_id != document_id or newer.document_id != document_id:
                return _error("Both versions must belong to this document.", 404)
            before = {k.normalized_keyword: k for k in older.keywords}
            after = {k.normalized_keyword: k for k in newer.keywords}
            added = [after[k] for k in sorted(after.keys() - before.keys())]
            removed = [before[k] for k in sorted(before.keys() - after.keys())]
            retained = []
            for key in sorted(before.keys() & after.keys()):
                retained.append({
                    "keyword": after[key].keyword,
                    "from_score": before[key].score,
                    "to_score": after[key].score,
                    "score_delta": round(after[key].score - before[key].score, 6),
                })
            return jsonify({"success": True, "document_id": document_id,
                "from": {"analysis_id": older.id, "version": (older.results_json or {}).get("analysis_version", 1)},
                "to": {"analysis_id": newer.id, "version": (newer.results_json or {}).get("analysis_version", 1)},
                "summary": {"added": len(added), "removed": len(removed), "retained": len(retained)},
                "added": [{"keyword": k.keyword, "score": k.score} for k in added],
                "removed": [{"keyword": k.keyword, "score": k.score} for k in removed],
                "retained": retained})
    except Exception:
        return _error("Version comparison is temporarily unavailable.", 503)


@intelligence_bp.post("/api/documents/<int:document_id>/versions/<int:analysis_id>/restore")
def restore_document_version(document_id, analysis_id):
    """Restore a prior result as a new immutable version; never overwrite history."""
    if _disabled():
        return _error("Persistent storage is not configured.", 503)
    try:
        from persistence.database import session_scope
        from persistence.models import Analysis, Document, IntelligenceResult, Keyword
        from sqlalchemy import func
        with session_scope() as session:
            document = session.scalar(
                select(Document).where(Document.id == document_id).with_for_update()
            )
            source = session.get(Analysis, analysis_id)
            if document is None or source is None or source.document_id != document_id:
                return _error("Analysis version was not found for this document.", 404)
            current_version = session.scalar(
                select(func.max(Analysis.version_number)).where(Analysis.document_id == document_id)
            ) or 0
            next_version = int(current_version) + 1
            restored = Analysis(
                document_id=document_id, version_number=next_version,
                method=source.method, top_n=source.top_n,
                diversity=source.diversity, processing_time_ms=0, status="restored",
                results_json={**(source.results_json or {}),
                              "analysis_version": next_version,
                              "restored_from_analysis_id": source.id,
                              "restore_type": "historical_snapshot"},
            )
            for row in source.keywords:
                restored.keywords.append(Keyword(
                    keyword=row.keyword, normalized_keyword=row.normalized_keyword,
                    score=row.score, rank=row.rank,
                ))
            session.add(restored)
            session.flush()
            session.add(IntelligenceResult(
                analysis_id=restored.id, kind="version_restore", version="1",
                payload={"source_analysis_id": source.id, "new_analysis_id": restored.id},
            ))
            payload = {"analysis_id": restored.id, "document_id": document_id,
                       "analysis_version": next_version,
                       "restored_from_analysis_id": source.id,
                       "method": restored.method,
                       "keywords": [{"keyword": row.keyword, "score": row.score, "rank": row.rank}
                                    for row in restored.keywords]}
        return jsonify({"success": True, "restored": payload}), 201
    except Exception:
        return _error("The selected version could not be restored.", 503)


@intelligence_bp.get("/api/intelligence/keywords")
def cross_document_keywords():
    if _disabled():
        return jsonify({"success": True, "enabled": False, "keywords": []})
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 100))
        from persistence.database import session_scope
        from persistence.models import Analysis, Keyword
        latest = (select(
                      Analysis.document_id.label("document_id"),
                      func.max(Analysis.version_number).label("version_number"),
                  )
                  .where(Analysis.document_id.is_not(None))
                  .group_by(Analysis.document_id).subquery())
        with session_scope() as session:
            rows = session.execute(
                select(Keyword.normalized_keyword, func.max(Keyword.keyword),
                       func.count(Keyword.id), func.count(func.distinct(Analysis.document_id)),
                       func.avg(Keyword.score))
                .join(Analysis, Analysis.id == Keyword.analysis_id)
                .join(latest, (latest.c.document_id == Analysis.document_id)
                      & (latest.c.version_number == Analysis.version_number))
                .group_by(Keyword.normalized_keyword)
                .order_by(func.count(func.distinct(Analysis.document_id)).desc(),
                          func.count(Keyword.id).desc(), Keyword.normalized_keyword.asc())
                .limit(limit)
            ).all()
            return jsonify({"success": True, "enabled": True, "keywords": [
                {"keyword": row[1], "analysis_occurrences": int(row[2]),
                 "document_count": int(row[3]), "average_score": round(float(row[4] or 0), 6)}
                for row in rows]})
    except (TypeError, ValueError):
        return _error("limit must be an integer.", 400)
    except Exception:
        return _error("Cross-document keyword intelligence is temporarily unavailable.", 503)


@intelligence_bp.get("/api/intelligence/trends")
def keyword_trends():
    if _disabled():
        return jsonify({"success": True, "enabled": False, "trends": []})
    try:
        days = max(1, min(int(request.args.get("days", 30)), 365))
        from datetime import datetime, timedelta, timezone
        from persistence.database import session_scope
        from persistence.models import Analysis, Keyword
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        with session_scope() as session:
            rows = session.execute(
                select(func.date(Analysis.created_at), func.count(func.distinct(Analysis.id)),
                       func.count(Keyword.id), func.count(func.distinct(Analysis.document_id)))
                .outerjoin(Keyword, Keyword.analysis_id == Analysis.id)
                .where(Analysis.created_at >= cutoff)
                .group_by(func.date(Analysis.created_at))
                .order_by(func.date(Analysis.created_at))
            ).all()
            return jsonify({"success": True, "enabled": True, "days": days, "trends": [
                {"date": str(row[0]), "analyses": int(row[1]),
                 "keywords": int(row[2]), "documents": int(row[3])}
                for row in rows]})
    except (TypeError, ValueError):
        return _error("days must be an integer.", 400)
    except Exception:
        return _error("Keyword trends are temporarily unavailable.", 503)


@intelligence_bp.get("/api/intelligence/insights")
def research_insights():
    if _disabled():
        return jsonify({"success": True, "enabled": False, "insights": {}})
    try:
        from persistence.database import session_scope
        from persistence.models import Analysis, Document, Keyword
        latest = (select(func.max(Analysis.id).label("analysis_id"))
                  .where(Analysis.document_id.is_not(None))
                  .group_by(Analysis.document_id).subquery())
        with session_scope() as session:
            documents = int(session.scalar(select(func.count(Document.id))) or 0)
            analyses = int(session.scalar(select(func.count(Analysis.id))) or 0)
            keyword_total = int(session.scalar(select(func.count(Keyword.id))) or 0)
            latest_count = int(session.scalar(select(func.count()).select_from(latest)) or 0)
            method_rows = session.execute(
                select(Analysis.method, func.count(Analysis.id))
                .group_by(Analysis.method).order_by(func.count(Analysis.id).desc())
            ).all()
            top_rows = session.execute(
                select(Keyword.keyword, func.count(func.distinct(Analysis.document_id)),
                       func.avg(Keyword.score))
                .join(Analysis, Analysis.id == Keyword.analysis_id)
                .join(latest, latest.c.analysis_id == Analysis.id)
                .group_by(Keyword.normalized_keyword, Keyword.keyword)
                .order_by(func.count(func.distinct(Analysis.document_id)).desc(),
                          func.avg(Keyword.score).desc()).limit(10)
            ).all()
            return jsonify({"success": True, "enabled": True, "insights": {
                "document_count": documents, "analysis_count": analyses,
                "keyword_count": keyword_total, "documents_with_analysis": latest_count,
                "method_usage": [{"method": row[0], "count": int(row[1])} for row in method_rows],
                "top_cross_document_keywords": [
                    {"keyword": row[0], "document_count": int(row[1]),
                     "average_score": round(float(row[2] or 0), 6)} for row in top_rows],
            }})
    except Exception:
        return _error("Research insights are temporarily unavailable.", 503)
