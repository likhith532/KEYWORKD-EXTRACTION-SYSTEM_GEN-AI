"""Persistence repository tests run against in-memory SQLite."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from persistence.models import Base
from persistence.repository import get_analysis, list_recent_analyses, save_analysis, serialize_analysis, save_document, serialize_document


def make_session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def test_save_and_read_analysis_with_keywords():
    engine, Session = make_session()
    with Session.begin() as session:
        saved = save_analysis(
            session,
            text="A realistic sample text about language processing and information retrieval.",
            method="ensemble",
            top_n=2,
            diversity=0.4,
            processing_time_ms=24,
            title="Sample research",
            keywords=[
                {"keyword": "Language Processing", "score": 0.92},
                {"keyword": "Information Retrieval", "score": 0.81},
            ],
            results={"engine_version": "existing"},
        )
        analysis_id = saved.id

    with Session() as session:
        analysis = get_analysis(session, analysis_id)
        assert analysis is not None
        assert analysis.document.title == "Sample research"
        assert analysis.method == "ensemble"
        assert [item.keyword for item in analysis.keywords] == [
            "Language Processing", "Information Retrieval"
        ]
        assert analysis.keywords[0].normalized_keyword == "language processing"
        assert analysis.results_json == {"engine_version": "existing", "analysis_version": 1}
        assert len(list_recent_analyses(session, 10)) == 1

    engine.dispose()


def test_recent_history_limit_is_bounded():
    engine, Session = make_session()
    with Session.begin() as session:
        for index in range(3):
            save_analysis(
                session,
                text=f"Distinct sample text for document number {index}.",
                method="rake",
                top_n=1,
                diversity=0.5,
                keywords=[],
            )
    with Session() as session:
        assert len(list_recent_analyses(session, 2)) == 2
        assert len(list_recent_analyses(session, 10000)) == 3
    engine.dispose()



def test_repeated_analysis_reuses_document_and_increments_version():
    engine, Session = make_session()
    sample = "A stable research document about language processing and information retrieval."
    with Session.begin() as session:
        first = save_analysis(
            session, text=sample, method="ensemble", top_n=2, diversity=0.5,
            keywords=[{"keyword": "Language Processing", "score": 0.9}],
        )
        first_id, document_id = first.id, first.document_id
    with Session.begin() as session:
        second = save_analysis(
            session, text=sample, method="yake", top_n=2, diversity=0.5,
            keywords=[{"keyword": "Information Retrieval", "score": 0.8}],
        )
        second_id = second.id
    with Session() as session:
        first = get_analysis(session, first_id)
        second = get_analysis(session, second_id)
        assert first.document_id == document_id == second.document_id
        assert first.version_number == 1
        assert second.version_number == 2
        assert serialize_analysis(first)["analysis_version"] == 1
        assert serialize_analysis(second)["analysis_version"] == 2
        assert "text" not in serialize_analysis(first)
        assert serialize_analysis(first)["character_count"] == len(sample)
        assert len(list_recent_analyses(session, 10)) == 2
    engine.dispose()



def test_save_document_deduplicates_by_content_and_preserves_original_metadata():
    engine, Session = make_session()
    sample = "Extracted document content for a repeatable research upload."
    with Session.begin() as session:
        first, created = save_document(
            session, title="First upload", source_type="txt", content=sample,
            metadata={"original_filename": "first.txt"},
        )
        first_id = first.id
    assert created is True
    with Session.begin() as session:
        second, created = save_document(
            session, title="Renamed upload", source_type="pdf", content=sample,
            metadata={"original_filename": "second.pdf"},
        )
        assert second.id == first_id
        assert created is False
        assert serialize_document(second)["title"] == "First upload"
        assert serialize_document(second)["metadata"]["original_filename"] == "first.txt"
    engine.dispose()
