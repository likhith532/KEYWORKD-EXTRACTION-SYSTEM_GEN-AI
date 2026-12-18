"""Opt-in smoke test against a dedicated Neon staging database.

This test never creates or drops tables. The workflow runs Alembic upgrade head
against NEON_STAGING_DATABASE_URL before this test. Use a dedicated staging DB.
"""
import os
import uuid
import pytest

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Set DATABASE_URL to a dedicated staging PostgreSQL database."
)


def test_live_postgres_round_trip_and_cleanup():
    from persistence.database import session_scope, check_database_connection
    from persistence.repository import (
        add_document_to_collection, create_collection, delete_analysis,
        delete_collection, get_analysis, save_analysis,
    )
    from persistence.models import Document

    assert check_database_connection()
    marker = uuid.uuid4().hex
    analysis_id = None
    collection_id = None
    document_id = None
    try:
        with session_scope() as session:
            analysis = save_analysis(
                session,
                text=f"Staging-only persistence verification {marker}: language processing and research.",
                method="ensemble", top_n=2, diversity=0.5,
                keywords=[{"keyword": "language processing", "score": 0.91}],
                title=f"Staging verification {marker}",
                results={"test_marker": marker},
            )
            analysis_id, document_id = analysis.id, analysis.document.id
            collection = create_collection(session, f"staging-{marker}")
            collection_id = collection["id"]
            assert add_document_to_collection(session, collection_id, document_id) is None
        with session_scope() as session:
            saved = get_analysis(session, analysis_id)
            assert saved is not None
            assert saved.results_json["test_marker"] == marker
            assert saved.keywords[0].keyword == "language processing"
            assert saved.document.content_hash
    finally:
        with session_scope() as session:
            if analysis_id is not None:
                delete_analysis(session, analysis_id)
            if collection_id is not None:
                delete_collection(session, collection_id)
            if document_id is not None:
                document = session.get(Document, document_id)
                if document is not None:
                    session.delete(document)
