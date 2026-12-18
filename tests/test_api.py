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


def test_document_parser_accepts_utf8_txt(client):
    import io
    r = client.post("/api/documents/parse", data={"file": (io.BytesIO(b"A sufficiently long UTF-8 article for keyword extraction."), "sample.txt")}, content_type="multipart/form-data")
    assert r.status_code == 200
    assert r.json["success"] is True
    assert "keyword extraction" in r.json["text"]


def test_document_parser_rejects_unsupported_file(client):
    import io
    r = client.post("/api/documents/parse", data={"file": (io.BytesIO(b"payload"), "sample.exe")}, content_type="multipart/form-data")
    assert r.status_code == 400


@pytest.mark.parametrize("payload", [None, [], {"text": "short"}, {"text": "A sufficiently long article for keyword extraction.", "top_n": 31}])
def test_compare_rejects_invalid_payloads(client, payload):
    r = client.post("/api/compare", json=payload)
    assert r.status_code == 400
    assert r.json["success"] is False

def test_topic_endpoint_rejects_short_text(client):
    r = client.post("/api/topics", json={"text": "too short"})
    assert r.status_code == 400
    assert r.json["success"] is False


def test_topic_endpoint_discovers_topics(client):
    text = ("Climate science studies global warming, carbon emissions and renewable energy. "
            "Solar power and wind energy can reduce greenhouse gas emissions. "
            "Hospitals provide patient care, medical diagnosis and public health services. "
            "Doctors use clinical research and medical technology to improve patient outcomes. "
            "Schools support student learning, teachers and educational development. "
            "Digital learning platforms provide courses and classroom resources.")
    r = client.post("/api/topics", json={"text": text, "num_topics": 3, "words_per_topic": 5})
    assert r.status_code == 200
    assert r.json["success"] is True
    assert len(r.json["topics"]) >= 2
    assert all(len(topic["keywords"]) == 5 for topic in r.json["topics"])


@pytest.mark.parametrize("value", [2.5, True, "2.5", "02"])
def test_topic_endpoint_rejects_non_integer_topic_count(client, value):
    text = "Climate science studies global warming, carbon emissions and renewable energy. " * 3
    response = client.post("/api/topics", json={"text": text, "num_topics": value})
    assert response.status_code == 400
    assert response.json["success"] is False


def test_topic_model_splits_newline_separated_document_sections():
    from model.topic_model import discover_topics
    text = (
        "Climate science studies global warming and renewable energy.\\n"
        "Solar power and wind energy reduce greenhouse gas emissions.\\r\\n"
        "Hospitals provide patient care and medical diagnosis services.\\n"
        "Doctors use clinical research and medical technology for outcomes.\\n"
    )
    result = discover_topics(text, num_topics=3, words_per_topic=5)
    assert result["segments_analyzed"] == 4
    assert len(result["topics"]) >= 2
