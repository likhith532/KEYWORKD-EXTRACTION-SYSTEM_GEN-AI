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
