"""Memory-bounded keyword extraction for Render's 512 MiB Free instance.

The KeyBERT-style option uses sentence-aware TF-IDF phrase relevance and MMR.
It is a lightweight local approximation, not transformer-backed KeyBERT; it
avoids PyTorch, Transformers, model downloads and embedding-model memory costs.
"""
import json
import math
import os
import re
import threading
from collections import Counter, defaultdict
from pathlib import Path

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from nltk.tokenize import wordpunct_tokenize
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer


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
        self.max_candidates = max(30, min(300, int(kc.get("max_candidates", 240))))
        self.max_features = max(100, min(5000, int(kc.get("max_features", 2500))))
        self.yake = Yake(lan=yc.get("language", "en"), n=int(yc.get("max_ngram", 3)),
                         dedupLim=float(yc.get("dedup_threshold", 0.7)),
                         dedupFunc="seqm", windowsSize=1, top=30)
        self.rake = Rake(
            stopwords=set(ENGLISH_STOP_WORDS),
            sentence_tokenizer=lambda value: re.split(r"(?<=[.!?])\\s+", value.strip()),
            word_tokenizer=wordpunct_tokenize,
            max_length=int(rc.get("max_length", 3)),
            min_length=int(rc.get("min_length", 1)),
        )
        self._rake_lock = threading.Lock()
        self._yake_lock = threading.Lock()
        weights = cfg.get("ensemble", {}).get("weights",
                    {"keybert": 0.5, "yake": 0.3, "rake": 0.2})
        raw = {m: max(0.0, float(weights.get(m, 0))) for m in self.METHODS[:3]}
        total = sum(raw.values())
        self.weights = ({m: value / total for m, value in raw.items()} if total else
                        {"keybert": 0.5, "yake": 0.3, "rake": 0.2})

    @staticmethod
    def _sentences(text):
        chunks = [part.strip() for part in re.split(r"(?<=[.!?])\\s+|[\\r\\n]+", text) if part.strip()]
        return chunks or [text]

    def extract_keybert(self, text, top_n=10, diversity=0.5):
        """Sentence-aware TF-IDF phrase ranking with lexical MMR diversity."""
        sentences = self._sentences(text)
        vectorizer = TfidfVectorizer(
            stop_words="english", max_features=self.max_features, dtype="float32",
            sublinear_tf=True, token_pattern=r"(?u)\\b[a-zA-Z][a-zA-Z0-9_-]+\\b",
        )
        try:
            vectorizer.fit_transform(sentences)
            idf = dict(zip(vectorizer.get_feature_names_out(), vectorizer.idf_))
        except ValueError:
            return []

        frequencies = Counter()
        sentence_presence = defaultdict(set)
        for sentence_index, sentence in enumerate(sentences):
            words = [word.lower() for word in wordpunct_tokenize(sentence)
                     if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", word)]
            for size in (1, 2, 3):
                for start in range(len(words) - size + 1):
                    phrase = tuple(words[start:start + size])
                    # Keep phrases contiguous in the source; never bridge across stopwords.
                    if any(token in ENGLISH_STOP_WORDS for token in phrase):
                        continue
                    frequencies[phrase] += 1
                    sentence_presence[phrase].add(sentence_index)
        if not frequencies:
            return []

        ranked = []
        for phrase, frequency in frequencies.items():
            mean_idf = sum(float(idf.get(token, 1.0)) for token in phrase) / len(phrase)
            spread = len(sentence_presence[phrase])
            score = (mean_idf * (1.0 + 0.22 * (len(phrase) - 1))
                     * (1.0 + 0.18 * math.log1p(frequency - 1))
                     * (1.0 + 0.12 * math.log1p(spread - 1)))
            ranked.append((" ".join(phrase), score, frozenset(phrase)))
        ranked.sort(key=lambda row: (-row[1], row[0]))
        ranked = ranked[:self.max_candidates]
        if not ranked:
            return []
        maximum = ranked[0][1] or 1.0
        normalized = [(term, score / maximum, words) for term, score, words in ranked]

        selected, remaining = [], list(range(len(normalized)))
        while remaining and len(selected) < min(int(top_n), len(normalized)):
            best_index, best_score = None, -float("inf")
            for index in remaining:
                _, relevance, words = normalized[index]
                redundancy = max(
                    (len(words & normalized[chosen][2]) / max(1, len(words | normalized[chosen][2]))
                     for chosen in selected), default=0.0)
                mmr = (1.0 - diversity) * relevance - diversity * redundancy
                if mmr > best_score:
                    best_index, best_score = index, mmr
            selected.append(best_index)
            remaining.remove(best_index)
        return [(normalized[i][0], round(float(normalized[i][1]), 4)) for i in selected]

    def extract_yake(self, text, top_n=10):
        with self._yake_lock:
            rows = self.yake.extract_keywords(text)[:top_n]
        return [(str(k), round(1 / (1 + max(0.0, float(v))), 4)) for k, v in rows]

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
            rows = (self.extract_keybert(text, top_n * 2, diversity) if method == "keybert"
                    else self.extract_yake(text, top_n * 2) if method == "yake"
                    else self.extract_rake(text, top_n * 2))
            for term, score in rows:
                key = term.casefold().strip()
                if key:
                    combined[key] = combined.get(key, 0.0) + weight * max(0.0, min(1.0, score))
        return [(key, round(value, 4)) for key, value in
                sorted(combined.items(), key=lambda item: (-item[1], item[0]))[:top_n]]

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
