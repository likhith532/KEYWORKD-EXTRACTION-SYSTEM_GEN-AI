"""Persistence repository tests run against isolated in-memory SQLite."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from persistence.models import Base, Document
from persistence.repository import (
    add_document_to_collection, create_collection, delete_analysis,
    delete_collection, get_analysis, list_collections, list_recent_analyses,
    remove_document_from_collection, save_analysis,
)


def make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def test_save_and_read_analysis_with_keywords():
    engine, Session = make_session()
    with Session.begin() as session:
        saved = save_analysis(
            session, text="A realistic sample text about language processing and information retrieval.",
            method="ensemble", top_n=2, diversity=0.4, processing_time_ms=24,
            title="Sample research",
            keywords=[{"keyword": "Language Processing", "score": 0.92},
                      {"keyword": "Information Retrieval", "score": 0.81}],
            results={"engine_version": "existing"},
        )
        analysis_id = saved.id
    with Session() as session:
        analysis = get_analysis(session, analysis_id)
        assert analysis is not None
        assert analysis.document.title == "Sample research"
        assert analysis.method == "ensemble"
        assert [item.keyword for item in analysis.keywords] == [
            "Language Processing", "Information Retrieval"]
        assert analysis.keywords[0].normalized_keyword == "language processing"
        assert analysis.results_json == {"engine_version": "existing"}
        assert len(list_recent_analyses(session, 10)) == 1
    engine.dispose()


def test_recent_history_limit_is_bounded():
    engine, Session = make_session()
    with Session.begin() as session:
        for index in range(3):
            save_analysis(session, text=f"Distinct sample text for document number {index}.",
                method="rake", top_n=1, diversity=0.5, keywords=[])
    with Session() as session:
        assert len(list_recent_analyses(session, 2)) == 2
        assert len(list_recent_analyses(session, 10000)) == 3
    engine.dispose()


def test_comparison_payload_and_collection_membership_are_persistent():
    engine, Session = make_session()
    with Session.begin() as session:
        comparison = {"results": {"yake": [{"keyword": "language", "score": 0.9}]}}
        analysis = save_analysis(session, text="Comparison document with enough content.",
            method="comparison", top_n=5, diversity=0.5, keywords=[],
            results=comparison, intelligence={"kind": "comparison", "payload": comparison})
        analysis_id = analysis.id
        document_id = analysis.document.id
        collection = create_collection(session, "Research collection", "Test group")
        collection_id = collection["id"]
        assert add_document_to_collection(session, collection_id, document_id) is None
        assert add_document_to_collection(session, collection_id, document_id) is None
    with Session() as session:
        saved = get_analysis(session, analysis_id)
        assert saved.results_json == comparison
        assert saved.intelligence_results[0].kind == "comparison"
        assert list_collections(session)[0]["document_count"] == 1
        assert remove_document_from_collection(session, collection_id, document_id)
        assert not remove_document_from_collection(session, collection_id, document_id)
    with Session.begin() as session:
        assert delete_analysis(session, analysis_id)
        assert delete_collection(session, collection_id)
    with Session() as session:
        assert get_analysis(session, analysis_id) is None
        assert list_collections(session) == []
    engine.dispose()


def test_repository_rejects_invalid_records():
    engine, Session = make_session()
    with Session.begin() as session:
        import pytest
        with pytest.raises(ValueError):
            save_analysis(session, text="short", method="ensemble", top_n=1,
                          diversity=0.5, keywords=[])
        with pytest.raises(ValueError):
            save_analysis(session, text="A valid enough document body.", method="invalid",
                          top_n=1, diversity=0.5, keywords=[])
        with pytest.raises(ValueError):
            save_analysis(session, text="A valid enough document body.", method="yake",
                          top_n=1, diversity=float("nan"), keywords=[])
    engine.dispose()
