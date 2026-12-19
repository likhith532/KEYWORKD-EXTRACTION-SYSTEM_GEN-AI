"""Flask application for the Journalism and Research Keyword Extraction System."""
import os
import time
import math
from flask import Flask, jsonify, render_template, request
from pathlib import Path
from werkzeug.utils import secure_filename
from document_ingestion import DocumentIngestionError, extract_document
from flask_cors import CORS
from model.extractor import KeywordExtractor
from persistence.collections_api import collections_bp
from persistence.intelligence_api import intelligence_bp

app = Flask(__name__, static_folder="static", template_folder="templates")
app.register_blueprint(collections_bp)
app.register_blueprint(intelligence_bp)
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_CONTENT_LENGTH", 2 * 1024 * 1024))
# Same-origin UI is the default; configure CORS_ORIGINS only for an external client.
if os.getenv('CORS_ORIGINS'):
    CORS(app, origins=[v.strip() for v in os.getenv('CORS_ORIGINS','').split(',') if v.strip()])
_extractor = None
_extractor_lock = __import__("threading").Lock()

def _persist_analysis(text, method, top_n, diversity, keywords, processing_time, results=None):
    """Persist only when configured; database outages never break extraction."""
    if not os.getenv("DATABASE_URL", "").strip():
        return {"enabled": False, "saved": False, "reason": "database_not_configured"}
    try:
        from persistence.database import session_scope
        from persistence.repository import save_analysis
        with session_scope() as session:
            saved = save_analysis(
                session, text=text, method=method, top_n=top_n, diversity=diversity,
                keywords=keywords, processing_time_ms=max(0, int(processing_time * 1000)),
                title="Text analysis", source_type="text", results=results or {},
            )
            return {"enabled": True, "saved": True, "document_id": saved.document_id,
                    "analysis_id": saved.id,
                    "analysis_version": (saved.results_json or {}).get("analysis_version", 1)}
    except Exception:
        app.logger.exception("Optional analysis persistence failed")
        return {"enabled": True, "saved": False, "reason": "database_unavailable"}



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

@app.post("/api/extract")
def extract_keywords():
    payload, error = validate_payload(request.get_json(silent=True))
    if error:
        return jsonify({"success":False,"error":error[0]}), error[1]
    try:
        start = time.perf_counter()
        rows = get_extractor().extract(payload["text"], payload["method"], payload["top_n"], payload["diversity"])
        elapsed = round(time.perf_counter()-start, 3)
        keywords = [{"keyword":word,"score":score} for word,score in rows]
        persistence = _persist_analysis(payload["text"], payload["method"], payload["top_n"],
                                        payload["diversity"], keywords, elapsed)
        return jsonify({"success":True,"method":payload["method"],"keywords":keywords,
                        "count":len(keywords),"processing_time":elapsed,
                        "persistence":persistence})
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
        elapsed = round(time.perf_counter()-start, 3)
        persistence = _persist_analysis(payload["text"], "ensemble", payload["top_n"],
                                        payload["diversity"], results.get("ensemble", []), elapsed,
                                        results={"algorithm_results": results})
        return jsonify({"success":True,"results":results,"processing_time":elapsed,
                        "persistence":persistence})
    except Exception:
        app.logger.exception("All-method extraction failed")
        return jsonify({"success":False,"error":"Keyword extraction failed. Please try again."}), 500


@app.post("/api/compare")
def compare_algorithms():
    """Run the existing four extractors on identical input and settings."""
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
        elapsed = round(time.perf_counter() - start, 3)
        persistence = _persist_analysis(payload["text"], "ensemble", payload["top_n"],
                                        payload["diversity"], results.get("ensemble", []), elapsed,
                                        results={"algorithm_results": results,
                                                 "common_keywords": common,
                                                 "keyword_method_counts": counts})
        return jsonify({"success": True, "results": results, "common_keywords": common,
                        "keyword_method_counts": counts, "processing_time": elapsed,
                        "persistence": persistence})
    except Exception:
        app.logger.exception("Algorithm comparison failed")
        return jsonify({"success": False, "error": "Comparison failed. Please try again."}), 500



@app.get("/api/analyses")
def persistent_analysis_history():
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"success": True, "enabled": False, "analyses": []})
    try:
        from persistence.database import session_scope
        from persistence.repository import list_recent_analyses, serialize_analysis
        with session_scope() as session:
            rows = list_recent_analyses(session, request.args.get("limit", 50))
            return jsonify({"success": True, "enabled": True,
                            "analyses": [serialize_analysis(row) for row in rows]})
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "limit must be an integer."}), 400
    except Exception:
        app.logger.exception("Persistent analysis history unavailable")
        return jsonify({"success": False, "error": "Persistent history is temporarily unavailable."}), 503


@app.get("/api/analyses/<int:analysis_id>")
def persistent_analysis_detail(analysis_id):
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import get_analysis, serialize_analysis
        with session_scope() as session:
            row = get_analysis(session, analysis_id)
            if row is None:
                return jsonify({"success": False, "error": "Analysis not found."}), 404
            return jsonify({"success": True, "analysis": serialize_analysis(row)})
    except Exception:
        app.logger.exception("Persistent analysis lookup failed")
        return jsonify({"success": False, "error": "Persistent analysis is temporarily unavailable."}), 503


@app.post("/api/documents")
def upload_persistent_document():
    """Extract and persist a bounded TXT, PDF or DOCX upload."""
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    uploaded = request.files.get("file")
    if uploaded is None:
        return jsonify({"success": False, "error": "Choose a document file to upload."}), 400
    original_name = (uploaded.filename or "").strip()
    safe_name = secure_filename(original_name)
    if not safe_name:
        return jsonify({"success": False, "error": "The uploaded filename is invalid."}), 400
    try:
        payload = uploaded.read(2 * 1024 * 1024 + 1)
        content, source_type, metadata = extract_document(safe_name, payload)
        metadata["original_filename"] = Path(original_name).name[:255]
        from persistence.database import session_scope
        from persistence.repository import save_document, serialize_document
        with session_scope() as session:
            document, created = save_document(
                session, title=Path(safe_name).stem[:255] or "Untitled document",
                source_type=source_type, content=content, metadata=metadata,
            )
            result = serialize_document(document)
        return jsonify({"success": True, "created": created, "document": result}), (201 if created else 200)
    except DocumentIngestionError as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        app.logger.exception("Document upload persistence failed")
        return jsonify({"success": False, "error": "Document upload could not be saved. Please retry."}), 503


@app.get("/api/documents/<int:document_id>")
def persistent_document_detail(document_id):
    """Return a stored document and its extracted text for the editor."""
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import get_document, serialize_document
        with session_scope() as session:
            document = get_document(session, document_id)
            if document is None:
                return jsonify({"success": False, "error": "Document not found."}), 404
            result = serialize_document(document, include_content=True)
            return jsonify({"success": True, "document": result})
    except Exception:
        app.logger.exception("Persistent document detail unavailable")
        return jsonify({"success": False, "error": "Document details are temporarily unavailable."}), 503


@app.get("/api/documents")
def persistent_document_library():
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"success": True, "enabled": False, "documents": []})
    try:
        from persistence.database import session_scope
        from persistence.repository import list_documents, list_document_analyses
        with session_scope() as session:
            documents = list_documents(session, request.args.get("limit", 50))
            payload = []
            for document in documents:
                analyses = list_document_analyses(session, document.id)
                payload.append({
                    "document_id": document.id, "title": document.title,
                    "source_type": document.source_type, "source_url": document.source_url,
                    "character_count": len(document.content or ""),
                    "created_at": document.created_at.isoformat() if document.created_at else None,
                    "analysis_count": len(analyses),
                    "latest_analysis_id": analyses[0].id if analyses else None,
                    "latest_analysis_version": (analyses[0].results_json or {}).get("analysis_version", 1) if analyses else None,
                })
            return jsonify({"success": True, "enabled": True, "documents": payload})
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "limit must be an integer."}), 400
    except Exception:
        app.logger.exception("Persistent document library unavailable")
        return jsonify({"success": False, "error": "Persistent document library is temporarily unavailable."}), 503



@app.post("/api/documents/<int:document_id>/analyze")
def analyze_persistent_document(document_id):
    """Run an existing extraction method against a stored document."""
    data = request.get_json(silent=True) or {}
    method = data.get("method", "ensemble")
    if method not in KeywordExtractor.METHODS:
        return jsonify({"success": False, "error": "Choose keybert, yake, rake or ensemble."}), 400
    try:
        top_n = int(data.get("top_n", 10))
        diversity = float(data.get("diversity", 0.5))
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "top_n and diversity must be numeric."}), 400
    if top_n < 1 or top_n > 30 or not 0 <= diversity <= 1:
        return jsonify({"success": False, "error": "top_n must be 1–30 and diversity must be between 0 and 1."}), 400
    if not os.getenv("DATABASE_URL", "").strip():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.repository import get_document, save_analysis, serialize_analysis
        with session_scope() as session:
            document = get_document(session, document_id)
            if document is None:
                return jsonify({"success": False, "error": "Document not found."}), 404
            content = document.content
            title = document.title
            source_type = document.source_type
        started = time.perf_counter()
        if method == "ensemble":
            raw = get_extractor().extract_all(content, top_n, diversity)
            results = {name: [{"keyword": word, "score": score} for word, score in rows]
                       for name, rows in raw.items()}
            keywords = results.get("ensemble", [])
            extra = {"algorithm_results": results}
        else:
            rows = get_extractor().extract(content, method, top_n, diversity)
            keywords = [{"keyword": word, "score": score} for word, score in rows]
            extra = {}
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        with session_scope() as session:
            analysis = save_analysis(
                session, text=content, method=method, top_n=top_n, diversity=diversity,
                keywords=keywords, processing_time_ms=elapsed_ms, title=title,
                source_type=source_type, results=extra,
            )
            result = serialize_analysis(analysis)
        return jsonify({"success": True, "analysis": result}), 201
    except Exception:
        app.logger.exception("Stored document analysis failed")
        return jsonify({"success": False, "error": "Document analysis failed. Please retry."}), 500


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"success":False,"error":"Request body is too large."}), 413

@app.errorhandler(404)
def not_found(_error):
    return jsonify({"success":False,"error":"Endpoint not found."}), 404

if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT",5000)),debug=os.getenv("FLASK_DEBUG","false").lower()=="true")
