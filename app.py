"""Flask application for the Journalism and Research Keyword Extraction System."""
import os
import time
import math
import io
from werkzeug.utils import secure_filename
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS
from model.extractor import KeywordExtractor

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_CONTENT_LENGTH", 1_048_576))
# Same-origin UI is the default; configure CORS_ORIGINS only for an external client.
if os.getenv('CORS_ORIGINS'):
    CORS(app, origins=[v.strip() for v in os.getenv('CORS_ORIGINS','').split(',') if v.strip()])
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
        keywords = [{"keyword":word,"score":score} for word,score in rows]
        return jsonify({"success":True,"method":payload["method"],"keywords":keywords,
                        "count":len(keywords),"processing_time":round(time.perf_counter()-start,3)})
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
        return jsonify({"success": True, "results": results, "common_keywords": common,
                        "keyword_method_counts": counts,
                        "processing_time": round(time.perf_counter() - start, 3)})
    except Exception:
        app.logger.exception("Algorithm comparison failed")
        return jsonify({"success": False, "error": "Comparison failed. Please try again."}), 500


@app.post("/api/documents/parse")
def parse_document():
    """Extract text from a bounded PDF, DOCX or TXT upload; no file is persisted."""
    if "file" not in request.files:
        return jsonify({"success": False, "error": "Choose a PDF, DOCX or TXT file."}), 400
    uploaded = request.files["file"]
    filename = secure_filename(uploaded.filename or "")
    extension = os.path.splitext(filename)[1].lower()
    if extension not in {".pdf", ".docx", ".txt"}:
        return jsonify({"success": False, "error": "Only PDF, DOCX and TXT files are supported."}), 400
    raw = uploaded.read(app.config["MAX_CONTENT_LENGTH"] + 1)
    if not raw or len(raw) > app.config["MAX_CONTENT_LENGTH"]:
        return jsonify({"success": False, "error": "File is empty or exceeds the upload size limit."}), 413
    try:
        if extension == ".txt":
            text = raw.decode("utf-8-sig")
        elif extension == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw), strict=True)
            if len(reader.pages) > 100:
                return jsonify({"success": False, "error": "PDFs are limited to 100 pages."}), 413
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        else:
            from docx import Document
            document = Document(io.BytesIO(raw))
            text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        text = text.strip()
        if len(text) < 10:
            return jsonify({"success": False, "error": "Could not extract at least 10 characters of text from this file."}), 400
        if len(text) > 50000:
            text = text[:50000]
        return jsonify({"success": True, "filename": filename, "text": text,
                        "characters": len(text)})
    except UnicodeDecodeError:
        return jsonify({"success": False, "error": "TXT files must use UTF-8 encoding."}), 400
    except Exception:
        app.logger.exception("Document parsing failed")
        return jsonify({"success": False, "error": "Unable to read this document. It may be damaged or scanned."}), 400


@app.post("/api/topics")
def analyze_topics():
    """Discover document topics using bounded Latent Dirichlet Allocation."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "A JSON object is required."}), 400
    text = data.get("text")
    if not isinstance(text, str) or len(text.strip()) < 30:
        return jsonify({"success": False, "error": "Provide at least 30 characters of text."}), 400
    if len(text) > 50000:
        return jsonify({"success": False, "error": "Text exceeds the 50,000 character limit."}), 413
    try:
        from model.topic_model import discover_topics
        started = time.perf_counter()
        result = discover_topics(text.strip(), data.get("num_topics", 5),
                                 data.get("words_per_topic", 8))
        result["processing_time"] = round(time.perf_counter() - started, 3)
        return jsonify({"success": True, **result})
    except (ValueError, TypeError) as exc:
        return jsonify({"success": False, "error": str(exc)}), 400
    except Exception:
        app.logger.exception("Topic modeling failed")
        return jsonify({"success": False, "error": "Topic modeling failed. Try a longer or more varied document."}), 500

@app.errorhandler(413)
def too_large(_error):
    return jsonify({"success":False,"error":"Request body is too large."}), 413

@app.errorhandler(404)
def not_found(_error):
    return jsonify({"success":False,"error":"Endpoint not found."}), 404

if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT",5000)),debug=os.getenv("FLASK_DEBUG","false").lower()=="true")
