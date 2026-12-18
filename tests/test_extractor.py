from unittest.mock import patch
import pytest
from model.extractor import KeywordExtractor


@pytest.fixture()
def extractor(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(
        '{"models":{"yake":{"language":"en"},"rake":{"language":"english"},'
        '"ensemble":{"weights":{"keybert":0.5,"yake":0.3,"rake":0.2}}}}'
    )
    with patch("yake.KeywordExtractor") as yake, patch("rake_nltk.Rake") as rake:
        yake.return_value.extract_keywords.return_value = [("central bank", 0.1)]
        rake.return_value.get_ranked_phrases_with_scores.return_value = [(4.0, "interest rates")]
        obj = KeywordExtractor(str(cfg))
        yield obj, yake, rake


def test_yake_method(extractor):
    obj, yake, _ = extractor
    assert obj.extract("Article text about central bank policy.", "yake")[0][0] == "central bank"
    yake.return_value.extract_keywords.assert_called_once()


def test_rake_method(extractor):
    obj, _, rake = extractor
    assert obj.extract("Article text about interest rates and policy.", "rake")[0][0] == "interest rates"
    rake.return_value.extract_keywords_from_text.assert_called_once()
    # RAKE receives local stopwords/tokenizers and must not need nltk.download().
    kwargs = rake.call_args.kwargs
    assert kwargs["stopwords"]
    assert callable(kwargs["sentence_tokenizer"])
    assert callable(kwargs["word_tokenizer"])


def test_invalid_method_rejected(extractor):
    with pytest.raises(ValueError):
        extractor[0].extract("Enough text to run the validation test.", "invalid")


def test_keybert_style_extraction_is_lightweight_and_bounded(extractor):
    obj, _, _ = extractor
    rows = obj.extract("Central bank policy affects inflation and employment. Economic growth, housing demand and consumer spending remain important.", method="keybert", top_n=5, diversity=0.5)
    assert rows and len(rows) <= 5
    assert all(0 <= score <= 1 for _, score in rows)


def test_ensemble_runs_with_lightweight_backend(extractor):
    obj, _, _ = extractor
    rows = obj.extract("Central bank policy affects inflation and employment. Economic growth, housing demand and consumer spending remain important.", method="ensemble", top_n=5, diversity=0.5)
    assert rows and len(rows) <= 5


def test_keybert_style_scores_distinguish_phrase_relevance(extractor):
    obj, _, _ = extractor
    article = (
        "The central bank announced a monetary policy decision after reviewing inflation. "
        "Financial markets reacted to the interest rate announcement. "
        "Economists assessed household spending, business investment and lending conditions. "
        "The central bank said inflation remains a priority for monetary policy."
    )
    rows = obj.extract(article, method="keybert", top_n=12, diversity=0.25)
    terms = [term for term, _ in rows]
    scores = [score for _, score in rows]
    assert any(" " in term for term in terms), "Expected meaningful multiword phrases"
    assert len(set(scores)) > 1, "Phrase relevance scores should not all be identical"
    assert all(0.0 <= score <= 1.0 for score in scores)
    assert all(" the " not in f" {term} " for term in terms)


def test_keybert_style_returns_empty_for_stopword_only_text(extractor):
    obj, _, _ = extractor
    assert obj.extract("the and or but if", method="keybert") == []
