"""Lightweight, bounded topic modeling for document intelligence."""
import re
from sklearn.decomposition import LatentDirichletAllocation
from sklearn.feature_extraction.text import CountVectorizer


def _bounded_integer(value, name, minimum, maximum):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}.")
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}.")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}.")
    if isinstance(value, str) and str(parsed) != value.strip():
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}.")
    if not minimum <= parsed <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")
    return parsed


def discover_topics(text, num_topics=5, words_per_topic=8):
    if not isinstance(text, str) or len(text.strip()) < 30:
        raise ValueError("Provide at least 30 characters of text.")
    num_topics = _bounded_integer(num_topics, "num_topics", 2, 10)
    words_per_topic = _bounded_integer(words_per_topic, "words_per_topic", 3, 15)

    # Split on sentence boundaries and all common newline styles.
    chunks = [
        part.strip()
        for part in re.split(r"(?<=[.!?])[ \t]+|[\r\n]+", text)
        if len(part.strip()) >= 12
    ]
    if len(chunks) < 2:
        chunks = [text.strip()]

    vectorizer = CountVectorizer(
        stop_words="english",
        max_features=1200,
        min_df=1,
        max_df=1.0,
        token_pattern=r"[A-Za-z][A-Za-z0-9_-]+",
    )
    matrix = vectorizer.fit_transform(chunks)
    terms = vectorizer.get_feature_names_out()
    if len(terms) < 3:
        raise ValueError("Not enough distinct terms to discover topics.")

    count = min(num_topics, max(2, len(terms) // 2), max(2, matrix.shape[0] * 2))
    model = LatentDirichletAllocation(
        n_components=count,
        max_iter=8,
        learning_method="batch",
        random_state=42,
        n_jobs=1,
    )
    distribution = model.fit_transform(matrix)
    topics = []
    for topic_index, weights in enumerate(model.components_):
        indices = weights.argsort()[::-1][:words_per_topic]
        topics.append({
            "topic_id": topic_index + 1,
            "label": " · ".join(terms[index] for index in indices[:3]),
            "keywords": [
                {"keyword": str(terms[index]), "weight": round(float(weights[index]), 4)}
                for index in indices
            ],
            "document_share": round(float(distribution[:, topic_index].mean()), 4),
        })
    topics.sort(key=lambda item: (-item["document_share"], item["topic_id"]))
    return {
        "topics": topics,
        "segments_analyzed": len(chunks),
        "vocabulary_size": int(len(terms)),
    }
