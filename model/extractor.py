"""Memory-bounded keyword extraction for Render's 512 MiB Free instance.

The KeyBERT option is a transparent local TF-IDF/MMR approximation. It deliberately
avoids PyTorch, Transformers and downloaded embedding models. YAKE and RAKE remain
independent extraction methods; Ensemble combines all three.
"""
import json
import os
import re
import threading
from pathlib import Path

# Prevent numerical libraries from creating large thread pools on small instances.
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np
from nltk.tokenize import wordpunct_tokenize
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class KeywordExtractor:
    METHODS = ("keybert", "yake", "rake", "ensemble")
    def __init__(self, config_path=None):
        path = Path(config_path) if config_path else Path(__file__).with_name("config.json")
        self.config = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        cfg = self.config.get("models", {})

        from yake import KeywordExtractor as Yake
        from rake_nltk import Rake

        yc, rc = cfg.get("yake", {}), cfg.get("rake", {})
        kc = cfg.get("keybert", {})
        self.max_candidates = max(20, min(300, int(kc.get("max_candidates", 200))))
        self.max_features = max(100, min(5000, int(kc.get("max_features", 2500))))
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
            sentence_tokenizer=lambda value: re.split(r"(?<=[.!?])\s+", value.strip()),
            word_tokenizer=wordpunct_tokenize,
            max_length=int(rc.get("max_length", 3)),
            min_length=int(rc.get("min_length", 1)),
        )
        self._rake_lock = threading.Lock()
        self._yake_lock = threading.Lock()
        weights = cfg.get("ensemble", {}).get(
            "weights", {"keybert": 0.5, "yake": 0.3, "rake": 0.2}
        )
        total = sum(max(0.0, float(weights.get(m, 0))) for m in self.METHODS[:3])
        self.weights = (
            {m: max(0.0, float(weights.get(m, 0))) / total for m in self.METHODS[:3]}
            if total else {"keybert": 0.5, "yake": 0.3, "rake": 0.2}
        )

    def extract_keybert(self, text, top_n=10, diversity=0.5):
        """Extract phrases with bounded TF-IDF relevance and MMR diversity.

        This is a lightweight KeyBERT-style alternative, not transformer-backed
        KeyBERT. Candidate and character-feature matrices are strictly bounded.
        """
        vectorizer = TfidfVectorizer(
            ngram_range=(1, 3),
            stop_words="english",
            max_features=self.max_features,
            dtype=np.float32,
            sublinear_tf=True,
        )
        matrix = vectorizer.fit_transform([text])
        terms = vectorizer.get_feature_names_out()
        relevance = matrix.toarray().ravel().astype(np.float32)
        if not len(terms):
            return []

        # Work only with the strongest bounded candidate set.
        count = min(self.max_candidates, len(terms))
        candidate_ids = np.argsort(relevance)[-count:][::-1]
        candidates = [str(terms[i]) for i in candidate_ids]
        scores = relevance[candidate_ids]
        if len(candidates) == 1:
            return [(candidates[0], round(float(scores[0]), 4))]

        char_vectorizer = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(2, 4), max_features=512,
            dtype=np.float32, norm="l2",
        )
        candidate_matrix = char_vectorizer.fit_transform(candidates)
        similarities = cosine_similarity(candidate_matrix).astype(np.float32)
        selected, remaining = [], list(range(len(candidates)))
        normalized = scores / (float(scores.max()) or 1.0)
        limit = min(int(top_n), len(candidates))

        while remaining and len(selected) < limit:
            best_id, best_value = None, -float("inf")
            for idx in remaining:
                redundancy = max((float(similarities[idx, chosen]) for chosen in selected), default=0.0)
                mmr = (1.0 - diversity) * float(normalized[idx]) - diversity * redundancy
                if mmr > best_value:
                    best_id, best_value = idx, mmr
            selected.append(best_id)
            remaining.remove(best_id)

        return [
            (candidates[i], round(float(normalized[i]), 4))
            for i in selected
        ]

    def extract_yake(self, text, top_n=10):
        # YAKE native scores are lower-is-better; this monotonic transform is not a probability.
        with self._yake_lock:
            rows = self.yake.extract_keywords(text)[:top_n]
        return [
            (str(k), round(1 / (1 + max(0.0, float(v))), 4))
            for k, v in rows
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
                    combined[key] = combined.get(key, 0.0) + weight * max(0.0, min(1.0, score))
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
        return {method: self.extract(text, method, top_n, diversity) for method in self.METHODS}
