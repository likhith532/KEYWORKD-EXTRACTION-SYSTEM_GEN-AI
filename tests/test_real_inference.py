"""Real-library smoke tests; these intentionally do not mock extraction engines."""
import pytest
from model.extractor import KeywordExtractor

TEXT = (
    "The central bank announced a monetary policy decision after reviewing inflation, "
    "consumer prices, employment, housing demand and economic growth. Financial markets "
    "reacted to the interest rate announcement, while economists assessed its effects "
    "on household spending, business investment and lending conditions."
)

@pytest.fixture(scope="module")
def extractor():
    return KeywordExtractor()

@pytest.mark.integration
@pytest.mark.parametrize("method", ["yake", "rake"])
def test_real_statistical_extractors_return_keywords(extractor, method):
    rows = extractor.extract(TEXT, method=method, top_n=8)
    assert rows, f"{method} returned no keywords"
    assert len(rows) <= 8
    assert all(isinstance(term, str) and term.strip() for term, _ in rows)
    assert all(0 <= float(score) <= 1 for _, score in rows)

@pytest.mark.integration
@pytest.mark.keybert
def test_real_ensemble_combines_all_three_extractors(extractor):
    rows = extractor.extract_ensemble(TEXT, top_n=8)
    assert rows
    assert len(rows) <= 8
    assert all(term.strip() for term, _ in rows)

@pytest.mark.integration
@pytest.mark.keybert
def test_lightweight_keybert_style_inference(extractor):
    rows = extractor.extract(TEXT, method="keybert", top_n=5, diversity=0.5)
    assert rows, "KeyBERT returned no keywords"
    assert len(rows) <= 5
    assert all(term.strip() for term, _ in rows)
    assert all(0 <= float(score) <= 1 for _, score in rows)
