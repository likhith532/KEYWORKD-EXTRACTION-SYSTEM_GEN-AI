import app as application
import pytest

class FakeExtractor:
    METHODS=("keybert","yake","rake","ensemble")
    def extract(self,text,method="ensemble",top_n=10,diversity=.5):
        return [(method+"-keyword",.75)][:top_n]
    def extract_all(self,text,top_n=10,diversity=.5):
        return {m:[(m+"-keyword",.75)] for m in self.METHODS}

@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(application,"get_extractor",lambda:FakeExtractor())
    application.app.config.update(TESTING=True)
    return application.app.test_client()

def test_health(client):
    r=client.get("/api/health")
    assert r.status_code==200 and r.json["status"]=="healthy"
    assert set(r.json["models"])==set(FakeExtractor.METHODS)

@pytest.mark.parametrize("method",["keybert","yake","rake","ensemble"])
def test_selected_method_is_used(client,method):
    r=client.post("/api/extract",json={"text":"A sufficiently long article for keyword extraction.","method":method})
    assert r.status_code==200 and r.json["method"]==method
    assert r.json["keywords"][0]["keyword"]==method+"-keyword"

def test_extract_all_returns_four_methods(client):
    r=client.post("/api/extract/all",json={"text":"A sufficiently long article for keyword extraction."})
    assert r.status_code==200 and set(r.json["results"])==set(FakeExtractor.METHODS)

@pytest.mark.parametrize("payload",[None,{},{"text":"short"},{"text":123}])
def test_bad_text_is_rejected(client,payload):
    r=client.post("/api/extract",json=payload)
    assert r.status_code==400

def test_bad_method_is_rejected(client):
    r=client.post("/api/extract",json={"text":"A sufficiently long article for keyword extraction.","method":"other"})
    assert r.status_code==400

def test_bad_top_n_is_rejected(client):
    r=client.post("/api/extract",json={"text":"A sufficiently long article for keyword extraction.","top_n":0})
    assert r.status_code==400


def test_homepage_renders_ui(client):
    r=client.get("/")
    assert r.status_code==200
    assert b"Find the words that" in r.data
    assert b"source-text" in r.data

def test_models_endpoint_lists_four_algorithms(client):
    r=client.get("/api/models")
    assert r.status_code==200
    assert {m["id"] for m in r.json["models"]}==set(FakeExtractor.METHODS)

@pytest.mark.parametrize("value",[1.5,True,"1.5","01"])
def test_non_integer_top_n_is_rejected(client,value):
    r=client.post("/api/extract",json={"text":"A sufficiently long article for keyword extraction.","top_n":value})
    assert r.status_code==400

@pytest.mark.parametrize("value",["NaN","Infinity","-Infinity"])
def test_non_finite_diversity_is_rejected(client,value):
    r=client.post("/api/extract",json={"text":"A sufficiently long article for keyword extraction.","diversity":value})
    assert r.status_code==400

def test_extract_all_rejects_non_object_json(client):
    r=client.post("/api/extract/all",json=["not","an","object"])
    assert r.status_code==400

def test_extract_all_rejects_invalid_top_n(client):
    r=client.post("/api/extract/all",json={"text":"A sufficiently long article for keyword extraction.","top_n":31})
    assert r.status_code==400

def test_compare_endpoint_returns_all_four_methods(client):
    r = client.post("/api/compare", json={"text": "A sufficiently long article for keyword extraction.", "top_n": 5, "diversity": 0.5})
    assert r.status_code == 200
    assert set(r.json["results"]) == set(FakeExtractor.METHODS)
    assert r.json["common_keywords"] == []
    assert r.json["keyword_method_counts"] == {f"{method}-keyword": 1 for method in FakeExtractor.METHODS}
    assert set(r.json["results"]) == set(FakeExtractor.METHODS)




def test_persistent_history_is_optional_without_database(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.get("/api/analyses")
    assert response.status_code == 200
    assert response.json == {"success": True, "enabled": False, "analyses": []}


def test_document_library_is_optional_without_database(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.get("/api/documents")
    assert response.status_code == 200
    assert response.json == {"success": True, "enabled": False, "documents": []}


def test_extraction_contract_reports_database_disabled_without_changing_results(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.post("/api/extract", json={
        "text": "A sufficiently long article for keyword extraction.", "method": "rake"
    })
    assert response.status_code == 200
    assert response.json["keywords"][0]["keyword"] == "rake-keyword"
    assert response.json["persistence"]["enabled"] is False
    assert response.json["persistence"]["saved"] is False



def test_document_analysis_requires_database(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.post("/api/documents/1/analyze", json={"method": "ensemble"})
    assert response.status_code == 503


def test_document_analysis_rejects_unknown_algorithm(client):
    response = client.post("/api/documents/1/analyze", json={"method": "unknown"})
    assert response.status_code == 400


def test_document_analysis_rejects_invalid_settings(client):
    response = client.post("/api/documents/1/analyze", json={"method": "rake", "top_n": 99})
    assert response.status_code == 400


def install_sqlite_persistence(monkeypatch):
    from contextlib import contextmanager
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from persistence.models import Base
    import persistence.database as database

    engine = create_engine("sqlite+pysqlite:///:memory:")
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

    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    monkeypatch.setattr(database, "session_scope", test_session_scope)
    return engine


def test_document_upload_persists_and_detail_returns_extracted_text(client, monkeypatch):
    from io import BytesIO
    engine = install_sqlite_persistence(monkeypatch)
    try:
        response = client.post(
            "/api/documents",
            data={"file": (BytesIO(b"Research on language processing and information retrieval."), "research.txt")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201
        assert response.json["success"] is True
        assert response.json["created"] is True
        document_id = response.json["document"]["document_id"]
        assert response.json["document"]["source_type"] == "txt"
        assert response.json["document"]["metadata"]["original_filename"] == "research.txt"

        detail = client.get(f"/api/documents/{document_id}")
        assert detail.status_code == 200
        assert detail.json["document"]["text"] == "Research on language processing and information retrieval."
    finally:
        engine.dispose()


def test_document_upload_deduplicates_identical_content(client, monkeypatch):
    from io import BytesIO
    engine = install_sqlite_persistence(monkeypatch)
    try:
        first = client.post(
            "/api/documents",
            data={"file": (BytesIO(b"Same research content for stable document identity."), "first.txt")},
            content_type="multipart/form-data",
        )
        second = client.post(
            "/api/documents",
            data={"file": (BytesIO(b"Same research content for stable document identity."), "renamed.txt")},
            content_type="multipart/form-data",
        )
        assert first.status_code == 201
        assert second.status_code == 200
        assert second.json["created"] is False
        assert second.json["document"]["document_id"] == first.json["document"]["document_id"]
    finally:
        engine.dispose()


def test_document_upload_rejects_unsupported_files(client, monkeypatch):
    from io import BytesIO
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:test@localhost/test")
    response = client.post(
        "/api/documents",
        data={"file": (BytesIO(b"not allowed"), "payload.exe")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "TXT, PDF or DOCX" in response.json["error"]


def test_document_analysis_accepts_frontend_maximum_of_50_keywords(client, monkeypatch):
    from io import BytesIO
    engine = install_sqlite_persistence(monkeypatch)
    try:
        upload = client.post(
            "/api/documents",
            data={"file": (BytesIO(b"Research on language processing and information retrieval."), "research.txt")},
            content_type="multipart/form-data",
        )
        assert upload.status_code == 201
        document_id = upload.json["document"]["document_id"]
        response = client.post(
            f"/api/documents/{document_id}/analyze",
            json={"method": "rake", "top_n": 50, "diversity": 0.5},
        )
        assert response.status_code == 201
        assert response.json["analysis"]["top_n"] == 50
        assert response.json["analysis"]["analysis_version"] == 1
    finally:
        engine.dispose()


def test_document_detail_requires_database_and_reports_missing_document(client, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert client.get("/api/documents/1").status_code == 503
    engine = install_sqlite_persistence(monkeypatch)
    try:
        assert client.get("/api/documents/999").status_code == 404
    finally:
        engine.dispose()
