# Keyword Extraction System

A Flask-based keyword extraction application for journalism and research. It provides four memory-conscious methods: **KeyBERT-style TF-IDF/MMR**, **YAKE**, **RAKE**, and a weighted **Ensemble**.

## Features
- Lightweight KeyBERT-style extraction using sentence-aware TF-IDF phrase relevance, phrase-frequency and sentence-spread signals, and token-overlap maximal marginal relevance (MMR). It avoids PyTorch, Transformers, model downloads and GPU memory; it is explicitly a lightweight approximation, not the original transformer-backed KeyBERT.
- Statistical extraction with YAKE.
- Phrase extraction with RAKE.
- Weighted ensemble that combines the three algorithms.
- Dark, responsive browser UI, sample article, keyword scores, and copy results.
- JSON API for single-method extraction and comparison across all methods.

## Project structure
```
app.py
model/
  __init__.py
  config.json
  extractor.py
templates/index.html
static/css/styles.css
static/js/app.js
tests/
requirements.txt
render.yaml
Keyword_Extraction_Training.ipynb
```

## Local setup (Python 3.11 recommended)
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m nltk.downloader punkt punkt_tab stopwords
python app.py
```
Open http://127.0.0.1:5000.

On Windows, `setup.bat` installs dependencies and NLTK resources; then run `run.bat`.

## API
### POST /api/extract
```json
{"text":"Your article text with at least ten characters.","method":"ensemble","top_n":10,"diversity":0.5}
```
Allowed methods: `keybert`, `yake`, `rake`, `ensemble`. `top_n` is 1–50 and `diversity` is 0–1.

### POST /api/extract/all
```json
{"text":"Your article text with at least ten characters.","top_n":10,"diversity":0.5}
```
Returns a separate result list for each of the four methods.

### GET /api/health and GET /api/models
Health/readiness metadata and descriptions of the available algorithms.

## Training notebook
The Colab notebook explores AG News and demonstrates the extraction approaches and benchmark flow. It is a research/training notebook, not a runtime prerequisite. The deployed runtime does not download or load transformer weights; its KeyBERT-style option uses bounded local TF-IDF/MMR instead.

## Tests
Install the dedicated test dependencies:
```bash
pip install -r requirements-test.txt
python -m nltk.downloader punkt punkt_tab stopwords
python -m playwright install --with-deps chromium
pytest -q
pytest -q tests/test_browser_e2e.py
```
GitHub Actions runs real lightweight inference tests for all four methods, the Chromium browser test, Python compilation, and checks that PyTorch and Transformers are absent from the runtime environment.

## Deployment
The Render Blueprint targets the Free plan, with one Gunicorn worker, two threads, bounded candidate features and no transformer runtime. The application is designed to reduce memory pressure on the 512 MiB instance; actual peak memory must still be measured on the live service. The production server uses Gunicorn and `/api/health` as its health check. Do not expose Flask debug mode in production.

## Notes on scores
Scores are ranking/display values, not calibrated probabilities. YAKE's native lower-is-better score is transformed monotonically for display; RAKE scores are normalized within the current document; KeyBERT-style scores are normalized sentence-aware phrase relevance values selected with token-overlap MMR diversity. Cross-method ensemble weights are a heuristic and should be evaluated against labelled data before making accuracy claims.

## NLP analytics workspace (feature branch)

The `feature/nlp-analytics-platform` branch adds a dashboard, existing-engine extraction workspace, four-method comparison, document text parsing, keyword analytics/word cloud, and analysis history.

- Dashboard statistics are derived from analysis records saved in the current browser.
- Analysis history currently uses browser `localStorage` (up to 100 records); it is browser/device-local, not a shared account database, and clearing browser storage removes it.
- PDF, DOCX and TXT uploads are parsed in memory and passed into the existing extraction workflow. Files are not persisted on the server. Uploads are limited by the existing 1 MiB request cap; PDFs are limited to 100 pages and extracted text is capped at 50,000 characters.
- `POST /api/compare` runs the same four existing algorithms with identical text and settings. Scores remain method-specific ranking values, not calibrated probabilities.
- `POST /api/documents/parse` accepts a multipart `file` field for PDF, DOCX or TXT and returns extracted text for user review.
- No login system, shared PostgreSQL history, durable document storage, batch processing, or admin workspace is included in this phase. Those require a persistent data service and separate security design.
- The existing `/api/extract`, `/api/extract/all`, `/api/models` and `/api/health` contracts remain available.

The Render Blueprint remains on the Free plan with a single Gunicorn worker and bounded uploads. Do not deploy the feature branch to production until CI and manual browser/API verification pass.
