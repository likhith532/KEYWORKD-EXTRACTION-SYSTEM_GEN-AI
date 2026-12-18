"""KeyBERT, YAKE, RAKE and weighted ensemble keyword extraction.

The compact MiniLM model and serialized inference reduce peak memory use on
small CPU-only hosts. RAKE uses local tokenizers and built-in stopwords.
"""
import json
import os
import re
import threading
from pathlib import Path

# Keep BLAS/tokenizer thread pools small on constrained single-instance hosts.
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from nltk.tokenize import wordpunct_tokenize
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS


class KeywordExtractor:
    METHODS = ("keybert", "yake", "rake", "ensemble")

    def __init__(self, config_path=None):
        path = Path(config_path) if config_path else Path(__file__).with_name("config.json")
        self.config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        cfg = self.config.get("models", {})

        from yake import KeywordExtractor as Yake
        from rake_nltk import Rake

        yc, rc = cfg.get("yake", {}), cfg.get("rake", {})
        self.yake = Yake(
            lan=yc.get("language", "en"),
            n=int(yc.get("max_ngram", 3)),
            dedupLim=float(yc.get("dedup_threshold", 0.7)),
            dedupFunc="seqm",
            windowsSize=1,
            top=30,
        )
        self.rake = Rake(
            stopwords=set(ENGLISH_STOP_WORDS),
            sentence_tokenizer=lambda value: re.split(r"(?<=[.!?])\\s+", value.strip()),
            word_tokenizer=wordpunct_tokenize,
            max_length=int(rc.get("max_length", 3)),
            min_length=int(rc.get("min_length", 1)),
        )
        self._keybert = None
        self._keybert_lock = threading.Lock()
        self._keybert_inference_lock = threading.Lock()
        self._rake_lock = threading.Lock()

        weights = cfg.get("ensemble", {}).get(
            "weights", {"keybert": 0.5, "yake": 0.3, "rake": 0.2}
        )
        total = sum(max(0.0, float(weights.get(m, 0))) for m in self.METHODS[:3])
        self.weights = (
            {m: max(0.0, float(weights.get(m, 0))) / total for m in self.METHODS[:3]}
            if total
            else {"keybert": 0.5, "yake": 0.3, "rake": 0.2}
        )

    def _get_keybert(self):
        if self._keybert is None:
            with self._keybert_lock:
                if self._keybert is None:
                    # Configure PyTorch before importing KeyBERT/transformers.
                    import torch
                    torch.set_num_threads(1)
                    try:
                        torch.set_num_interop_threads(1)
                    except RuntimeError:
                        pass
                    from keybert import KeyBERT
                    name = self.config.get("models", {}).get("keybert", {}).get(
                        "model_name", "paraphrase-MiniLM-L3-v2"
                    )
                    self._keybert = KeyBERT(model=name)
        return self._keybert

    def extract_keybert(self, text, top_n=10, diversity=0.5):
        # Serialize embedding inference to avoid concurrent model-memory spikes.
        with self._keybert_inference_lock:
            rows = self._get_keybert().extract_keywords(
                text,
                keyphrase_ngram_range=(1, 3),
                stop_words="english",
                use_mmr=True,
                diversity=diversity,
                top_n=top_n,
            )
        return [(str(k), round(float(v), 4)) for k, v in rows]

    def extract_yake(self, text, top_n=10):
        # YAKE native scores are lower-is-better; this transform is not a probability.
        return [
            (str(k), round(1 / (1 + max(0.0, float(v))), 4))
            for k, v in self.yake.extract_keywords(text)[:top_n]
        ]

    def extract_rake(self, text, top_n=10):
        with self._rake_lock:
            self.rake.extract_keywords_from_text(text)
            rows = self.rake.get_ranked_phrases_with_scores()[:top_n]
        if not rows:
            return []
        maximum = max(float(score) for score, _ in rows) or 1.0
        return [(str(term), round(float(score) / maximum, 4)) for score, term in rows]

    def extract_ensemble(self, text, top_n=10, diversity=0.5):
        combined = {}
        for method, weight in self.weights.items():
            rows = (
                self.extract_keybert(text, top_n * 2, diversity)
                if method == "keybert"
                else self.extract_yake(text, top_n * 2)
                if method == "yake"
                else self.extract_rake(text, top_n * 2)
            )
            for term, score in rows:
                key = term.casefold().strip()
                if key:
                    combined[key] = combined.get(key, 0.0) + weight * max(
                        0.0, min(1.0, score)
                    )
        return [
            (key, round(value, 4))
            for key, value in sorted(combined.items(), key=lambda item: item[1], reverse=True)[:top_n]
        ]

    def extract(self, text, method="ensemble", top_n=10, diversity=0.5):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Text must be a non-empty string.")
        method = method.lower().strip()
        if method not in self.METHODS:
            raise ValueError("Unsupported extraction method.")
        if not 1 <= int(top_n) <= 50:
            raise ValueError("top_n must be between 1 and 50.")
        if not 0 <= float(diversity) <= 1:
            raise ValueError("diversity must be between 0 and 1.")

        text = text.strip()
        if method == "keybert":
            return self.extract_keybert(text, int(top_n), float(diversity))
        if method == "yake":
            return self.extract_yake(text, int(top_n))
        if method == "rake":
            return self.extract_rake(text, int(top_n))
        return self.extract_ensemble(text, int(top_n), float(diversity))

    def extract_all(self, text, top_n=10, diversity=0.5):
        return {
            method: self.extract(text, method, top_n, diversity)
            for method in self.METHODS
        }
