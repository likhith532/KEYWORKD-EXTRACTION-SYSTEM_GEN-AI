"""Flask application for the Journalism and Research Keyword Extraction System."""
import os
import time
import math
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from model.extractor import KeywordExtractor

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_CONTENT_LENGTH", 1_048_576))
if os.getenv("CORS_ORIGINS"):
    CORS(app, origins=[v.strip() for v in os.getenv("CORS_ORIGINS", "").split(",") if v.strip()])
_extractor = None
_extractor_lock = __import__("threading").Lock()


def get_extractor():
    global _extractor
    if _extractor is None:
        with _extractor_lock:
            if _extractor is None:
                _extractor = KeywordExtractor(config_path=os.path.join(os.path.dirname(__file__), "model", "config.json"))
    return _extractor


def validate_payload(data, max_top_n=50):
    if not isinstance(data, dict):
        return None, ("A JSON object is required.", 400)
    text = data.get("text")
    if not isinstance(text, str) or len(text.strip()) < 10:
        return None, ("Please provide text containing at least 10 characters.", 400)
    if len(text) > 50_000:
        return None, ("Text exceeds the 50,000 character limit.", 413)
    method = data.get("method", "ensemble")
    if not isinstance(method, str) or method.lower() not in KeywordExtractor.METHODS:
        return None, ("Invalid method. Choose keybert, yake, rake, or ensemble.", 400)
    raw_top_n = data.get("top_n", 10)
    raw_diversity = data.get("diversity", 0.5)
    try:
        if isinstance(raw_top_n, bool):
            raise ValueError
        top_n = int(raw_top_n)
        if isinstance(raw_top_n, float) and not raw_top_n.is_integer():
            raise ValueError
        if isinstance(raw_top_n, str) and str(top_n) != raw_top_n.strip():
            raise ValueError
        diversity = float(raw_diversity)
        if not math.isfinite(diversity):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return None, ("top_n must be an integer and diversity must be a finite number.", 400)
    if not 1 <= top_n <= max_top_n:
        return None, (f"top_n must be between 1 and {max_top_n}.", 400)
    if not 0 <= diversity <= 1:
        return None, ("diversity must be between 0 and 1.", 400)
    return {"text": text.strip(), "method": method.lower(), "top_n": top_n, "diversity": diversity}, None


def _database_configured():
    from persistence.database import database_url
    try:
        return bool(database_url())
    except RuntimeError:
        app.logger.exception("Invalid optional DATABASE_URL; continuing without persistence")
        return False


def _persist_analysis(*, text, method, top_n, diversity, keywords, elapsed, title="Text analysis",
                      source_type="text", results=None, intelligence=None):
    """Best-effort persistence; never changes the extraction API's success contract."""
    if not _database_configured():
        return None
    try:
        from persistence.database import session_scope
        from persistence.repository import save_analysis
        with session_scope() as session:
            record = save_analysis(
                session, text=text, method=method, top_n=top_n, diversity=diversity,
                keywords=keywords, processing_time_ms=max(0, int(elapsed * 1000)),
                title=title, source_type=source_type, results=results or {},
                intelligence=intelligence,
            )
            return record.id
    except Exception:
        app.logger.exception("Analysis persistence failed; extraction result is still returned")
        return None


def _analysis_json(record):
    return {
        "id": record.id,
        "document_id": record.document_id,
        "title": record.document.title if record.document else "Text analysis",
        "text": record.document.content if record.document else "",
        "method": record.method,
        "top_n": record.top_n,
        "diversity": record.diversity,
        "processing_time": (record.processing_time_ms or 0) / 1000,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "keywords": [{"keyword": item.keyword, "score": item.score} for item in record.keywords],
        "results": record.results_json or {},
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health_check():
    return jsonify({"status": "healthy", "message": "Keyword Extraction API is running",
                    "models": list(KeywordExtractor.METHODS)})


@app.get("/api/models")
def models_info():
    return jsonify({"models": [
        {"id":"keybert","name":"KeyBERT","description":"Lightweight TF-IDF and maximal marginal relevance (MMR) ranking; no transformer download","best_for":"Fast local phrase ranking with diversity control","speed":"Fast"},
        {"id":"yake","name":"YAKE","description":"Statistical keyword extraction","best_for":"Fast extraction without a neural model","speed":"Very fast"},
        {"id":"rake","name":"RAKE","description":"Graph-based phrase extraction","best_for":"Multi-word keyphrases","speed":"Fast"},
        {"id":"ensemble","name":"Ensemble","description":"Weighted combination of lightweight TF-IDF/MMR, YAKE and RAKE","best_for":"Combined keyword coverage","speed":"Fast"}
    ]})


@app.get("/api/persistence/status")
def persistence_status():
    try:
        configured = _database_configured()
    except RuntimeError:
        return jsonify({"enabled": False, "configured": True, "available": False,
                        "message": "DATABASE_URL is invalid; extraction remains available."}), 200
    if not configured:
        return jsonify({"enabled": False, "configured": False, "available": False,
                        "message": "Browser-local history mode; DATABASE_URL is not configured."})
    from persistence.database import check_database_connection
    available = check_database_connection()
    return jsonify({"enabled": available, "configured": True, "available": available,
                    "message": "PostgreSQL persistence is ready." if available else
                    "PostgreSQL is configured but unavailable; extraction remains available."})


@app.post("/api/extract")
def extract_keywords():
    payload, error = validate_payload(request.get_json(silent=True))
    if error:
        return jsonify({"success":False,"error":error[0]}), error[1]
    try:
        start = time.perf_counter()
        rows = get_extractor().extract(payload["text"], payload["method"], payload["top_n"], payload["diversity"])
        elapsed = time.perf_counter() - start
        keywords = [{"keyword":word,"score":score} for word,score in rows]
        analysis_id = _persist_analysis(text=payload["text"], method=payload["method"],
            top_n=payload["top_n"], diversity=payload["diversity"], keywords=keywords, elapsed=elapsed)
        response = {"success":True,"method":payload["method"],"keywords":keywords,
                    "count":len(keywords),"processing_time":round(elapsed,3)}
        if analysis_id is not None:
            response["analysis_id"] = analysis_id
            response["persistence"] = "saved"
        elif _database_configured():
            response["persistence"] = "unavailable"
        return jsonify(response)
    except Exception:
        app.logger.exception("Keyword extraction failed")
        return jsonify({"success":False,"error":"Keyword extraction failed. Please try again or choose another method."}), 500


@app.post("/api/extract/all")
def extract_all_methods():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success":False,"error":"A JSON object is required."}), 400
    payload, error = validate_payload({**data,"method":"ensemble"}, max_top_n=30)
    if error:
        return jsonify({"success":False,"error":error[0]}), error[1]
    try:
        start = time.perf_counter()
        raw = get_extractor().extract_all(payload["text"],payload["top_n"],payload["diversity"])
        results = {method:[{"keyword":word,"score":score} for word,score in rows] for method,rows in raw.items()}
        return jsonify({"success":True,"results":results,"processing_time":round(time.perf_counter()-start,3)})
    except Exception:
        app.logger.exception("All-method extraction failed")
        return jsonify({"success":False,"error":"Keyword extraction failed. Please try again."}), 500


@app.post("/api/compare")
def compare_algorithms():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "A JSON object is required."}), 400
    payload, error = validate_payload({**data, "method": "ensemble"}, max_top_n=30)
    if error:
        return jsonify({"success": False, "error": error[0]}), error[1]
    try:
        start = time.perf_counter()
        raw = get_extractor().extract_all(payload["text"], payload["top_n"], payload["diversity"])
        results = {method: [{"keyword": word, "score": score} for word, score in rows]
                   for method, rows in raw.items()}
        sets = [{row["keyword"].casefold() for row in rows} for rows in results.values()]
        common = sorted(set.intersection(*sets)) if sets else []
        counts = {}
        for rows in results.values():
            for row in rows:
                key = row["keyword"].casefold()
                counts[key] = counts.get(key, 0) + 1
        elapsed = time.perf_counter() - start
        flat = [{"keyword": row["keyword"], "score": row["score"]}
                for method_rows in results.values() for row in method_rows]
        analysis_id = _persist_analysis(text=payload["text"], method="comparison",
            top_n=payload["top_n"], diversity=payload["diversity"], keywords=flat[:payload["top_n"]],
            elapsed=elapsed, title="Algorithm comparison", results={"results": results,
            "common_keywords": common, "keyword_method_counts": counts},
            intelligence={"kind": "comparison", "payload": {"results": results,
            "common_keywords": common, "keyword_method_counts": counts}})
        response = {"success": True, "results": results, "common_keywords": common,
                    "keyword_method_counts": counts, "processing_time": round(elapsed, 3)}
        if analysis_id is not None:
            response["analysis_id"] = analysis_id
            response["persistence"] = "saved"
        elif _database_configured():
            response["persistence"] = "unavailable"
        return jsonify(response)
    except Exception:
        app.logger.exception("Algorithm comparison failed")
        return jsonify({"success": False, "error": "Comparison failed. Please try again."}), 500


@app.get("/api/analyses")
def analyses_list():
    if not _database_configured():
        return jsonify({"enabled": False, "analyses": []})
    try:
        from persistence.database import session_scope
        from persistence.repository import list_recent_analyses
        limit = request.args.get("limit", "50")
        if not limit.isdigit() or not 1 <= int(limit) <= 100:
            return jsonify({"error": "limit must be an integer between 1 and 100."}), 400
        method = request.args.get("method")
        query = request.args.get("q", "").strip()[:120]
        with session_scope() as session:
            records = list_recent_analyses(session, int(limit), method=method, query=query)
            return jsonify({"enabled": True, "analyses": [_analysis_json(x) for x in records]})
    except Exception:
        app.logger.exception("Could not list persisted analyses")
        return jsonify({"error": "Analysis history is temporarily unavailable."}), 503


@app.get("/api/analyses/<int:analysis_id>")
def analysis_detail(analysis_id):
    if not _database_configured():
        return jsonify({"error": "Persistent history is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import get_analysis
        with session_scope() as session:
            record = get_analysis(session, analysis_id)
            if record is None:
                return jsonify({"error": "Analysis not found."}), 404
            return jsonify({"analysis": _analysis_json(record)})
    except Exception:
        app.logger.exception("Could not load persisted analysis")
        return jsonify({"error": "Analysis is temporarily unavailable."}), 503


@app.delete("/api/analyses/<int:analysis_id>")
def analysis_delete(analysis_id):
    if not _database_configured():
        return jsonify({"error": "Persistent history is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import delete_analysis
        with session_scope() as session:
            if not delete_analysis(session, analysis_id):
                return jsonify({"error": "Analysis not found."}), 404
        return jsonify({"success": True})
    except Exception:
        app.logger.exception("Could not delete persisted analysis")
        return jsonify({"error": "Analysis could not be deleted."}), 503


@app.get("/api/collections")
def collections_list():
    if not _database_configured():
        return jsonify({"enabled": False, "collections": []})
    try:
        from persistence.database import session_scope
        from persistence.repository import list_collections
        with session_scope() as session:
            return jsonify({"enabled": True, "collections": list_collections(session)})
    except Exception:
        app.logger.exception("Could not list collections")
        return jsonify({"error": "Collections are temporarily unavailable."}), 503


@app.post("/api/collections")
def collection_create():
    if not _database_configured():
        return jsonify({"error": "Persistent history is not configured."}), 503
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "A JSON object is required."}), 400
    name = data.get("name")
    description = data.get("description")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 160:
        return jsonify({"error": "Collection name must contain 1–160 characters."}), 400
    if description is not None and (not isinstance(description, str) or len(description) > 2000):
        return jsonify({"error": "Description must be a string of at most 2,000 characters."}), 400
    try:
        from persistence.database import session_scope
        from persistence.repository import create_collection
        with session_scope() as session:
            item = create_collection(session, name.strip(), description)
        return jsonify({"collection": item}), 201
    except Exception:
        app.logger.exception("Could not create collection")
        return jsonify({"error": "Collection could not be created."}), 503


@app.post("/api/collections/<int:collection_id>/documents")
def collection_add_document(collection_id):
    if not _database_configured():
        return jsonify({"error": "Persistent history is not configured."}), 503
    data = request.get_json(silent=True)
    document_id = data.get("document_id") if isinstance(data, dict) else None
    if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id < 1:
        return jsonify({"error": "document_id must be a positive integer."}), 400
    try:
        from persistence.database import session_scope
        from persistence.repository import add_document_to_collection
        with session_scope() as session:
            result = add_document_to_collection(session, collection_id, document_id)
            if result == "collection_missing":
                return jsonify({"error": "Collection not found."}), 404
            if result == "document_missing":
                return jsonify({"error": "Document not found."}), 404
        return jsonify({"success": True})
    except Exception:
        app.logger.exception("Could not add document to collection")
        return jsonify({"error": "Document could not be added to collection."}), 503


@app.delete("/api/collections/<int:collection_id>/documents/<int:document_id>")
def collection_remove_document(collection_id, document_id):
    if not _database_configured():
        return jsonify({"error": "Persistent history is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import remove_document_from_collection
        with session_scope() as session:
            if not remove_document_from_collection(session, collection_id, document_id):
                return jsonify({"error": "Collection membership not found."}), 404
        return jsonify({"success": True})
    except Exception:
        app.logger.exception("Could not remove collection membership")
        return jsonify({"error": "Collection membership could not be removed."}), 503


@app.delete("/api/collections/<int:collection_id>")
def collection_delete(collection_id):
    if not _database_configured():
        return jsonify({"error": "Persistent history is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import delete_collection
        with session_scope() as session:
            if not delete_collection(session, collection_id):
                return jsonify({"error": "Collection not found."}), 404
        return jsonify({"success": True})
    except Exception:
        app.logger.exception("Could not delete collection")
        return jsonify({"error": "Collection could not be deleted."}), 503


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"success":False,"error":"Request body is too large."}), 413


@app.errorhandler(404)
def not_found(_error):
    return jsonify({"success":False,"error":"Endpoint not found."}), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT",5000)),debug=os.getenv("FLASK_DEBUG","false").lower()=="true")
