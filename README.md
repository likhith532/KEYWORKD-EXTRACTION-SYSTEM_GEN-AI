# Keyword Extraction System

A Flask-based keyword extraction application for journalism and research. It preserves the project's four intended methods: **KeyBERT**, **YAKE**, **RAKE**, and a weighted **Ensemble**.

## Features
- Lightweight KeyBERT-style extraction using bounded TF-IDF candidate ranking and maximal marginal relevance (MMR), without PyTorch, Transformers, model downloads or GPU memory.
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
The Colab notebook explores AG News and demonstrates the extraction approaches and benchmark flow. It is a research/training notebook, not a runtime prerequisite: the application loads the configured sentence-transformer model on the first KeyBERT request. The first KeyBERT request may take longer while model weights are downloaded and cached. The other algorithms do not require that transformer model.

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
Scores are ranking/display values, not calibrated probabilities. YAKE's native lower-is-better score is transformed monotonically for display; RAKE scores are normalized within the current document; KeyBERT-style scores are normalized TF-IDF relevance values selected with MMR diversity. Cross-method ensemble weights are a heuristic and should be evaluated against labelled data before making accuracy claims.
