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
