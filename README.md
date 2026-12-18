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



## Optional PostgreSQL persistence (feature branch)

Basic keyword extraction remains available when `DATABASE_URL` is absent or PostgreSQL is temporarily unavailable. The database is only used by persistence-backed features; extraction routes do not open a database connection.

The persistence foundation uses SQLAlchemy 2.x, psycopg 3 and Alembic. It defines documents, analyses, ranked keywords, research collections, collection membership, and versioned intelligence-result records. Foreign keys use explicit cascade behavior and common history/search columns are indexed. The single-worker Render Free deployment is configured for a one-connection pool with no overflow and short connection/pool timeouts.

Set `DATABASE_URL` in the local environment or Render environment settings using the Neon connection string (do not commit credentials). The connection URL is normalized to the installed psycopg 3 driver and TLS is required when no `sslmode` is specified.

Run the initial schema migration only after setting the database URL:

```bash
alembic upgrade head
```

To inspect migration status:

```bash
alembic current
alembic history
```

The initial migration is intended for a new, dedicated application database. Do not run its downgrade against a database containing unrelated data. Automated persistence/schema tests use in-memory SQLite and do not require Neon credentials. The production extraction endpoints remain independent of database availability.


## Persistent NLP analytics (optional PostgreSQL)

When `DATABASE_URL` is configured, successful single-method extraction and algorithm comparisons are saved as document + analysis records. Ranked keywords are stored separately; comparison outputs are also stored as versioned intelligence-result payloads. The dashboard reads history and statistics from PostgreSQL, and users can open/delete analyses and create/delete research collections. Collection membership is managed through the API.

Without a valid and reachable database, the four extraction algorithms continue to run and the browser falls back to local history. A persistence failure is reported separately from extraction success; it does not silently claim that a record was saved to PostgreSQL.

Persistence API:
- `GET /api/persistence/status`
- `GET /api/analyses?limit=50&method=yake&q=research`
- `GET /api/analyses/{id}`, `DELETE /api/analyses/{id}`
- `GET /api/collections`, `POST /api/collections`, `DELETE /api/collections/{id}`
- `POST /api/collections/{id}/documents`
- `DELETE /api/collections/{id}/documents/{document_id}`

For real PostgreSQL verification, create a **dedicated Neon staging database** and add its connection string as the GitHub Actions repository secret `NEON_STAGING_DATABASE_URL`. The optional CI step runs `alembic upgrade head` and a write/read/cleanup smoke test against that staging database. Do not use a production connection string for this secret. No production database migration or Render environment change is performed by this branch.
