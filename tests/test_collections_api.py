from io import BytesIO

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app as application
from persistence.models import Base


@pytest.fixture()
def collection_client(monkeypatch):
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    from contextlib import contextmanager
    import persistence.database as database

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

    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setattr(database, "session_scope", test_session_scope)
    application.app.config.update(TESTING=True)
    yield application.app.test_client()
    engine.dispose()


def _create_document(client):
    response = client.post(
        "/api/documents",
        data={"file": (BytesIO(b"Research collection content for persistent document management."), "paper.txt")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    return response.json["document"]["document_id"]


def _create_collection(client, name="NLP research"):
    response = client.post("/api/collections", json={"name": name, "description": "Research papers"})
    assert response.status_code == 201
    return response.json["collection"]["collection_id"]


def test_collections_are_optional_without_database(collection_client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = collection_client.get("/api/collections")
    assert response.status_code == 200
    assert response.json == {"success": True, "enabled": False, "collections": []}
    assert collection_client.post("/api/collections", json={"name": "Work"}).status_code == 503


def test_create_list_and_get_collection_with_documents(collection_client):
    document_id = _create_document(collection_client)
    collection_id = _create_collection(collection_client)
    added = collection_client.post(
        f"/api/collections/{collection_id}/documents", json={"document_id": document_id}
    )
    assert added.status_code == 201
    assert added.json["created"] is True
    detail = collection_client.get(f"/api/collections/{collection_id}")
    assert detail.status_code == 200
    assert detail.json["collection"]["document_count"] == 1
    assert detail.json["collection"]["documents"][0]["document_id"] == document_id
    listed = collection_client.get("/api/collections")
    assert listed.status_code == 200
    assert listed.json["collections"][0]["name"] == "NLP research"


def test_collection_membership_is_idempotent_and_removable(collection_client):
    document_id = _create_document(collection_client)
    collection_id = _create_collection(collection_client)
    url = f"/api/collections/{collection_id}/documents"
    first = collection_client.post(url, json={"document_id": document_id})
    second = collection_client.post(url, json={"document_id": document_id})
    assert first.status_code == 201 and first.json["created"] is True
    assert second.status_code == 200 and second.json["created"] is False
    removed = collection_client.delete(f"{url}/{document_id}")
    assert removed.status_code == 200
    assert removed.json["collection"]["document_count"] == 0
    assert collection_client.delete(f"{url}/{document_id}").status_code == 404


def test_collection_validation_duplicate_and_update(collection_client):
    collection_id = _create_collection(collection_client, "Research")
    duplicate = collection_client.post("/api/collections", json={"name": " research "})
    assert duplicate.status_code == 409
    assert collection_client.post("/api/collections", json={"name": " "}).status_code == 400
    updated = collection_client.patch(
        f"/api/collections/{collection_id}", json={"name": "Updated research", "description": ""}
    )
    assert updated.status_code == 200
    assert updated.json["collection"]["name"] == "Updated research"
    assert updated.json["collection"]["description"] is None


def test_collection_not_found_and_delete(collection_client):
    assert collection_client.get("/api/collections/999").status_code == 404
    assert collection_client.patch("/api/collections/999", json={"name": "Missing"}).status_code == 404
    assert collection_client.delete("/api/collections/999").status_code == 404
    collection_id = _create_collection(collection_client)
    deleted = collection_client.delete(f"/api/collections/{collection_id}")
    assert deleted.status_code == 200 and deleted.json["deleted"] is True
    assert collection_client.get(f"/api/collections/{collection_id}").status_code == 404


def test_collection_membership_validates_document_ids(collection_client):
    collection_id = _create_collection(collection_client)
    assert collection_client.post(
        f"/api/collections/{collection_id}/documents", json={"document_id": "1"}
    ).status_code == 400
    assert collection_client.post(
        f"/api/collections/{collection_id}/documents", json={"document_id": 999}
    ).status_code == 404
