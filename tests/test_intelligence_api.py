"""API tests for immutable analysis versions and cross-document intelligence."""
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app as application
import persistence.database as database
from persistence.models import Base
from persistence.repository import save_analysis


@pytest.fixture()
def intelligence_client(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def session_scope():
        session = Session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setattr(database, "session_scope", session_scope)
    application.app.config.update(TESTING=True)
    client = application.app.test_client()
    yield client, Session, engine
    engine.dispose()


def seed_versions(Session):
    with Session.begin() as session:
        first = save_analysis(
            session, text="A research document about climate policy and renewable energy.",
            method="ensemble", top_n=3, diversity=.5,
            keywords=[{"keyword": "climate policy", "score": .9},
                      {"keyword": "renewable energy", "score": .8}],
        )
        document_id, first_id = first.document_id, first.id
    with Session.begin() as session:
        second = save_analysis(
            session, text="A research document about climate policy and renewable energy.",
            method="yake", top_n=3, diversity=.4,
            keywords=[{"keyword": "climate policy", "score": .95},
                      {"keyword": "solar power", "score": .7}],
        )
        second_id = second.id
    return document_id, first_id, second_id


def test_version_list_compare_and_restore_are_immutable(intelligence_client):
    client, Session, _ = intelligence_client
    document_id, first_id, second_id = seed_versions(Session)

    history = client.get(f"/api/documents/{document_id}/versions")
    assert history.status_code == 200
    assert [v["id"] for v in history.json["versions"]] == [second_id, first_id]
    assert [v["analysis_version"] for v in history.json["versions"]] == [2, 1]
    assert all("text" not in v for v in history.json["versions"])

    comparison = client.get(
        f"/api/documents/{document_id}/versions/compare?from={first_id}&to={second_id}"
    )
    assert comparison.status_code == 200
    assert comparison.json["summary"] == {"added": 1, "removed": 1, "retained": 1}
    assert comparison.json["added"][0]["keyword"] == "solar power"
    assert comparison.json["removed"][0]["keyword"] == "renewable energy"
    assert comparison.json["retained"][0]["score_delta"] == pytest.approx(.05)

    restored = client.post(f"/api/documents/{document_id}/versions/{first_id}/restore")
    assert restored.status_code == 201
    assert restored.json["restored"]["analysis_version"] == 3
    from persistence.models import Analysis
    with Session() as session:
        restored_row = session.get(Analysis, restored.json["restored"]["analysis_id"])
        assert restored_row.version_number == 3
    assert restored.json["restored"]["restored_from_analysis_id"] == first_id
    assert [k["keyword"] for k in restored.json["restored"]["keywords"]] == [
        "climate policy", "renewable energy"
    ]

    history_after = client.get(f"/api/documents/{document_id}/versions")
    assert len(history_after.json["versions"]) == 3
    assert history_after.json["versions"][0]["id"] == restored.json["restored"]["analysis_id"]
    assert history_after.json["versions"][1]["id"] == second_id


def test_version_comparison_rejects_versions_from_other_documents(intelligence_client):
    client, Session, _ = intelligence_client
    document_id, first_id, _ = seed_versions(Session)
    with Session.begin() as session:
        other = save_analysis(
            session, text="A separate document about public health research.",
            method="rake", top_n=2, diversity=.5, keywords=[],
        )
        other_id = other.id
    response = client.get(
        f"/api/documents/{document_id}/versions/compare?from={first_id}&to={other_id}"
    )
    assert response.status_code == 404


def test_cross_document_keywords_and_insights_use_latest_version_per_document(intelligence_client):
    client, Session, _ = intelligence_client
    document_id, _, _ = seed_versions(Session)
    with Session.begin() as session:
        save_analysis(
            session, text="A separate document about climate policy and public health.",
            method="rake", top_n=3, diversity=.5,
            keywords=[{"keyword": "climate policy", "score": .88},
                      {"keyword": "public health", "score": .82}],
        )

    keywords = client.get("/api/intelligence/keywords")
    assert keywords.status_code == 200
    climate = next(item for item in keywords.json["keywords"] if item["keyword"] == "climate policy")
    assert climate["document_count"] == 2
    assert climate["analysis_occurrences"] == 2

    insights = client.get("/api/intelligence/insights")
    assert insights.status_code == 200
    assert insights.json["insights"]["document_count"] == 2
    assert insights.json["insights"]["documents_with_analysis"] == 2
    assert insights.json["insights"]["analysis_count"] == 3


def test_trends_endpoint_and_validation(intelligence_client):
    client, Session, _ = intelligence_client
    seed_versions(Session)
    response = client.get("/api/intelligence/trends?days=30")
    assert response.status_code == 200
    assert response.json["days"] == 30
    assert sum(item["analyses"] for item in response.json["trends"]) == 2
    assert client.get("/api/intelligence/trends?days=invalid").status_code == 400


def test_intelligence_endpoints_remain_optional_without_database(intelligence_client, monkeypatch):
    client, _, _ = intelligence_client
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert client.get("/api/intelligence/keywords").json["enabled"] is False
    assert client.get("/api/intelligence/trends").json["enabled"] is False
    assert client.get("/api/intelligence/insights").json["enabled"] is False
    assert client.get("/api/documents/1/versions").status_code == 503
