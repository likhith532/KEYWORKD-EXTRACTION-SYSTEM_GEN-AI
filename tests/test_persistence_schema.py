"""Schema tests use SQLite and do not require a live Neon database."""
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from persistence.models import (
    Analysis, Base, Collection, CollectionDocument, Document,
    IntelligenceResult, Keyword,
)


def test_schema_creates_expected_tables_and_indexes():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    inspector = inspect(engine)

    assert set(inspector.get_table_names()) == {
        "documents", "analyses", "keywords", "collections",
        "collection_documents", "intelligence_results",
    }
    assert "ix_analyses_method_created" in {
        item["name"] for item in inspector.get_indexes("analyses")
    }
    assert "ix_keywords_normalized_keyword" in {
        item["name"] for item in inspector.get_indexes("keywords")
    }
    engine.dispose()


def test_document_analysis_keyword_and_collection_relationships():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    with Session.begin() as session:
        document = Document(
            title="Test research",
            source_type="text",
            content="A sample research document.",
            content_hash="a" * 64,
        )
        analysis = Analysis(
            document=document,
            method="ensemble",
            top_n=5,
            diversity=0.5,
            results_json={"success": True},
        )
        analysis.keywords.append(Keyword(
            keyword="sample research",
            normalized_keyword="sample research",
            score=0.9,
            rank=1,
        ))
        collection = Collection(name="Research set")
        collection.document_links.append(CollectionDocument(document=document))
        session.add_all([analysis, collection])

    with Session() as session:
        saved = session.query(Analysis).one()
        assert saved.document.title == "Test research"
        assert saved.keywords[0].keyword == "sample research"
        assert session.query(CollectionDocument).count() == 1

    engine.dispose()
