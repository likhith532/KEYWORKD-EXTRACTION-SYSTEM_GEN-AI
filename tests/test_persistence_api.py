"""Flask API tests for optional PostgreSQL-backed history and collections."""
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app as application
import persistence.database as database
from persistence.models import Base
from model.extractor import KeywordExtractor


class FakeExtractor:
    METHODS = ("keybert", "yake", "rake", "ensemble")
    def extract(self, text, method="ensemble", top_n=10, diversity=.5):
        return [(method + "-keyword", .75)]
    def extract_all(self, text, top_n=10, diversity=.5):
        return {method: [(method + "-keyword", .75)] for method in self.METHODS}


@pytest.fixture()
def client(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def test_session_scope():
        session = Session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    monkeypatch.setattr(application, "get_extractor", lambda: FakeExtractor())
    monkeypatch.setattr(application, "_database_configured", lambda: True)
    monkeypatch.setattr(database, "session_scope", test_session_scope)
    application.app.config.update(TESTING=True)
    yield application.app.test_client()
    engine.dispose()


def test_extract_preserves_contract_and_persists_analysis(client):
    response = client.post("/api/extract", json={
        "text": "A sufficiently long article for keyword extraction and analysis.",
        "method": "yake", "top_n": 5, "diversity": .4})
    assert response.status_code == 200
    assert response.json["method"] == "yake"
    assert response.json["keywords"][0]["keyword"] == "yake-keyword"
    assert response.json["persistence"] == "saved"
    history = client.get("/api/analyses")
    assert history.status_code == 200
    assert len(history.json["analyses"]) == 1
    analysis_id = response.json["analysis_id"]
    detail = client.get(f"/api/analyses/{analysis_id}")
    assert detail.status_code == 200
    assert detail.json["analysis"]["text"].startswith("A sufficiently long")
    assert detail.json["analysis"]["keywords"][0]["keyword"] == "yake-keyword"
    assert client.delete(f"/api/analyses/{analysis_id}").status_code == 200
    assert client.get(f"/api/analyses/{analysis_id}").status_code == 404


def test_comparison_and_collection_endpoints_are_persistent(client):
    response = client.post("/api/compare", json={
        "text": "A sufficiently long article for keyword extraction and comparison.",
        "top_n": 5, "diversity": .5})
    assert response.status_code == 200
    assert response.json["persistence"] == "saved"
    analysis = client.get(f"/api/analyses/{response.json['analysis_id']}").json["analysis"]
    assert analysis["method"] == "comparison"
    assert set(analysis["results"]["results"]) == set(FakeExtractor.METHODS)
    collection = client.post("/api/collections", json={
        "name": "Research set", "description": "Saved comparison documents"})
    assert collection.status_code == 201
    collection_id = collection.json["collection"]["id"]
    document_id = analysis["document_id"]
    added = client.post(f"/api/collections/{collection_id}/documents",
                        json={"document_id": document_id})
    assert added.status_code == 200
    assert client.get("/api/collections").json["collections"][0]["document_count"] == 1
    assert client.delete(f"/api/collections/{collection_id}/documents/{document_id}").status_code == 200
    assert client.delete(f"/api/collections/{collection_id}").status_code == 200


def test_collection_validation_and_missing_records(client):
    assert client.post("/api/collections", json={"name": " "}).status_code == 400
    assert client.post("/api/collections/999/documents", json={"document_id": 999}).status_code == 404
    assert client.delete("/api/analyses/999").status_code == 404
