"""Neon PostgreSQL end-to-end checks for persistent research workflows.

Runs only when DATABASE_URL points to a dedicated staging database. Test rows
are uniquely named and only the documents created by this test are removed.
"""
from __future__ import annotations

import os
import uuid
from io import BytesIO

import pytest

import app as app_module
import persistence.database as database
from persistence.models import Document

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(
        not os.getenv("DATABASE_URL", "").strip(),
        reason="NEON_STAGING_DATABASE_URL is not configured",
    ),
]


class DeterministicStagingExtractor:
    """Keep this test focused on PostgreSQL persistence, not model inference."""

    METHODS = ("keybert", "yake", "rake", "ensemble")

    def __init__(self, shared_term: str) -> None:
        self.calls = 0
        self.shared_term = shared_term

    def extract_all(self, text: str, top_n: int = 10, diversity: float = 0.5):
        self.calls += 1
        variant = {
            1: "climate adaptation",
            2: "renewable energy",
            3: "public health",
        }.get(self.calls, "research policy")
        rows = [(self.shared_term, 0.95), (variant, 0.82)]
        return {method: rows[:top_n] for method in self.METHODS}

    def extract(self, text: str, method: str = "ensemble", top_n: int = 10, diversity: float = 0.5):
        return self.extract_all(text, top_n, diversity)[method]


def test_neon_persistent_document_version_and_intelligence_workflow(monkeypatch):
    """Verify migrations, writes, version history, restore and aggregates on PostgreSQL."""
    database.clear_engine_cache()
    engine = database.get_engine()
    token = uuid.uuid4().hex
    title_a = f"staging-verification-{token}-climate"
    title_b = f"staging-verification-{token}-health"
    created_document_ids: list[int] = []
    shared_term = f"shared-research-{token}"
    extractor = DeterministicStagingExtractor(shared_term)

    monkeypatch.setattr(app_module, "get_extractor", lambda: extractor)
    app_module.app.config.update(TESTING=True)
    client = app_module.app.test_client()

    try:
        # The migration step must have run before this test. Confirm both the
        # PostgreSQL connection and the expected current schema revision.
        with engine.connect() as connection:
            assert connection.exec_driver_sql("SELECT 1").scalar_one() == 1
            revision = connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).scalar_one()
            assert revision == "0002_analysis_version_number"

        first_content = (
            f"{token} Climate adaptation research explores renewable infrastructure, "
            "regional resilience, energy transitions and public institutions."
        ).encode("utf-8")
        first_upload = client.post(
            "/api/documents",
            data={"file": (BytesIO(first_content), f"{title_a}.txt")},
            content_type="multipart/form-data",
        )
        assert first_upload.status_code == 201, first_upload.get_json()
        document_a = first_upload.get_json()["document"]
        doc_a_id = document_a["document_id"]
        created_document_ids.append(doc_a_id)

        first_analysis = client.post(
            f"/api/documents/{doc_a_id}/analyze",
            json={"method": "ensemble", "top_n": 5, "diversity": 0.5},
        )
        assert first_analysis.status_code == 201, first_analysis.get_json()
        version_1 = first_analysis.get_json()["analysis"]
        assert version_1["analysis_version"] == 1

        second_analysis = client.post(
            f"/api/documents/{doc_a_id}/analyze",
            json={"method": "ensemble", "top_n": 5, "diversity": 0.5},
        )
        assert second_analysis.status_code == 201, second_analysis.get_json()
        version_2 = second_analysis.get_json()["analysis"]
        assert version_2["analysis_version"] == 2
        assert version_2["version_number"] == 2

        history = client.get(f"/api/documents/{doc_a_id}/versions")
        assert history.status_code == 200, history.get_json()
        assert [item["id"] for item in history.get_json()["versions"][:2]] == [
            version_2["id"], version_1["id"]
        ]

        comparison = client.get(
            f"/api/documents/{doc_a_id}/versions/compare"
            f"?from={version_1['id']}&to={version_2['id']}"
        )
        assert comparison.status_code == 200, comparison.get_json()
        diff = comparison.get_json()
        assert diff["summary"] == {"added": 1, "removed": 1, "retained": 1}
        assert diff["added"][0]["keyword"] == "renewable energy"
        assert diff["removed"][0]["keyword"] == "climate adaptation"

        restored_response = client.post(
            f"/api/documents/{doc_a_id}/versions/{version_1['id']}/restore"
        )
        assert restored_response.status_code == 201, restored_response.get_json()
        restored = restored_response.get_json()["restored"]
        assert restored["analysis_version"] == 3
        assert restored["restored_from_analysis_id"] == version_1["id"]

        restored_history = client.get(f"/api/documents/{doc_a_id}/versions").get_json()["versions"]
        assert len(restored_history) == 3
        assert {item["id"] for item in restored_history} >= {
            version_1["id"], version_2["id"], restored["analysis_id"]
        }

        second_content = (
            f"{token} Public health research considers population outcomes, "
            "community prevention, clinical access and evidence quality."
        ).encode("utf-8")
        second_upload = client.post(
            "/api/documents",
            data={"file": (BytesIO(second_content), f"{title_b}.txt")},
            content_type="multipart/form-data",
        )
        assert second_upload.status_code == 201, second_upload.get_json()
        document_b = second_upload.get_json()["document"]
        doc_b_id = document_b["document_id"]
        created_document_ids.append(doc_b_id)

        second_document_analysis = client.post(
            f"/api/documents/{doc_b_id}/analyze",
            json={"method": "ensemble", "top_n": 5, "diversity": 0.5},
        )
        assert second_document_analysis.status_code == 201, second_document_analysis.get_json()
        assert second_document_analysis.get_json()["analysis"]["analysis_version"] == 1

        keyword_response = client.get("/api/intelligence/keywords?limit=100")
        assert keyword_response.status_code == 200, keyword_response.get_json()
        shared = next(
            item for item in keyword_response.get_json()["keywords"]
            if item["keyword"] == shared_term
        )
        assert shared["document_count"] == 2
        assert shared["analysis_occurrences"] == 2

        trends_response = client.get("/api/intelligence/trends?days=365")
        assert trends_response.status_code == 200, trends_response.get_json()
        assert sum(item["analyses"] for item in trends_response.get_json()["trends"]) >= 4

        insights_response = client.get("/api/intelligence/insights")
        assert insights_response.status_code == 200, insights_response.get_json()
        insights = insights_response.get_json()["insights"]
        assert insights["document_count"] >= 2
        assert insights["analysis_count"] >= 4
        assert insights["documents_with_analysis"] >= 2
        assert any(item["method"] == "ensemble" for item in insights["method_usage"])

        # A fresh client/session sees the same records, proving they were
        # committed to PostgreSQL rather than held only in request memory.
        reopened_client = app_module.app.test_client()
        persisted = reopened_client.get("/api/analyses?limit=100")
        assert persisted.status_code == 200, persisted.get_json()
        persistent_analysis_ids = [
            version_1["id"], version_2["id"], restored["analysis_id"],
            second_document_analysis.get_json()["analysis"]["id"],
        ]
        for analysis_id in persistent_analysis_ids:
            record = reopened_client.get(f"/api/analyses/{analysis_id}")
            assert record.status_code == 200, record.get_json()
            assert record.get_json()["analysis"]["id"] == analysis_id
    finally:
        # Delete only these uniquely created staging test documents. ORM
        # cascades remove their analysis, keyword and collection-link rows.
        try:
            with database.session_scope() as session:
                for document_id in created_document_ids:
                    document = session.get(Document, document_id)
                    if document is not None:
                        session.delete(document)
        finally:
            database.clear_engine_cache()
