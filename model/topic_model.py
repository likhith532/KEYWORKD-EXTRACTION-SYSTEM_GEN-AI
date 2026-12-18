"""Lightweight, bounded topic modeling for document intelligence.

Uses scikit-learn LDA over a capped vocabulary. No transformer or external
model download is required, keeping the feature suitable for the small preview.
"""
import re
from sklearn.decomposition import LatentDirichletAllocation
from sklearn.feature_extraction.text import CountVectorizer


def discover_topics(text, num_topics=5, words_per_topic=8):
    if not isinstance(text, str) or len(text.strip()) < 30:
        raise ValueError("Provide at least 30 characters of text.")
    if not 2 <= int(num_topics) <= 10:
        raise ValueError("num_topics must be between 2 and 10.")
    if not 3 <= int(words_per_topic) <= 15:
        raise ValueError("words_per_topic must be between 3 and 15.")

    # Split on paragraphs/sentences; each chunk is one LDA document.
    chunks = [part.strip() for part in re.split(r"(?<=[.!?])\\s+|[\\r\\n]+", text)
              if len(part.strip()) >= 12]
    if len(chunks) < 2:
        chunks = [text.strip()]
    vectorizer = CountVectorizer(stop_words="english", max_features=1200,
                                 min_df=1, max_df=1.0, token_pattern=r"(?u)\\b[a-zA-Z][a-zA-Z0-9_-]+\\b")
    matrix = vectorizer.fit_transform(chunks)
    terms = vectorizer.get_feature_names_out()
    if len(terms) < 3:
        raise ValueError("Not enough distinct terms to discover topics.")
    count = min(int(num_topics), max(2, len(terms) // 2), max(2, matrix.shape[0] * 2))
    model = LatentDirichletAllocation(
        n_components=count, max_iter=8, learning_method="batch",
        random_state=42, n_jobs=1
    )
    distribution = model.fit_transform(matrix)
    topics = []
    for topic_index, weights in enumerate(model.components_):
        indices = weights.argsort()[::-1][:int(words_per_topic)]
        topics.append({
            "topic_id": topic_index + 1,
            "label": " · ".join(terms[index] for index in indices[:3]),
            "keywords": [{"keyword": str(terms[index]), "weight": round(float(weights[index]), 4)}
                         for index in indices],
            "document_share": round(float(distribution[:, topic_index].mean()), 4)
        })
    topics.sort(key=lambda item: (-item["document_share"], item["topic_id"]))
    return {"topics": topics, "segments_analyzed": len(chunks),
            "vocabulary_size": int(len(terms))}
