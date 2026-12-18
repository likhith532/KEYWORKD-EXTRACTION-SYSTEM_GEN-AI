# Keyword Extraction System

A Flask-based keyword extraction application for journalism and research. It preserves the project's four intended methods: **KeyBERT**, **YAKE**, **RAKE**, and a weighted **Ensemble**.

## Features
- Semantic keyword extraction with KeyBERT and the all-MiniLM-L6-v2 sentence-transformer.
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
pytest -q -m "not keybert"
pytest -q tests/test_browser_e2e.py
```
The separate KeyBERT CPU integration workflow downloads the real sentence-transformer model and runs the KeyBERT and full ensemble inference tests:
```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
pytest -q tests/test_real_inference.py -m keybert
```
GitHub Actions runs the statistical integration tests, Chromium browser test, Python compilation, and the separate KeyBERT CPU integration workflow.

## Deployment
The repository includes a Render Blueprint in `render.yaml`. It installs CPU-only PyTorch to avoid pulling CUDA-enabled packages into the web service and configures the `1c-2g` plan (1 CPU, 2 GB RAM). Render currently lists this plan at $25/month for compute; workspace fees, usage, taxes, and pricing changes may affect the total. The 512 MB Starter plan is not recommended for this transformer-backed application. The Blueprint has not been applied and no Keyword Extraction service has been created. Review the current [Render compute plans](https://render.com/docs/compute-plans) and [pricing](https://render.com/pricing) before approving deployment. The production server uses Gunicorn and `/api/health` as its health check. Do not expose Flask debug mode in production.

## Notes on scores
Scores are ranking/display values, not calibrated probabilities. YAKE's native lower-is-better score is transformed monotonically for display; RAKE scores are normalized within the current document; KeyBERT scores are cosine-similarity based. Cross-method ensemble weights are a heuristic and should be evaluated against labelled data before making accuracy claims.
