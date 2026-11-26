import pytest
from fastapi.testclient import TestClient
from tripmind.config import Settings
from tripmind.main import create_app

@pytest.fixture
def client(tmp_path):
    app=create_app(Settings(_env_file=None,database_url=f"sqlite:///{tmp_path/'test.db'}",llm_mode="mock",tools_mode="mock"))
    with TestClient(app) as client: yield client

@pytest.fixture
def session_id(client): return client.post("/api/sessions").json()["session_id"]

def send(client,sid,text,request_id="00000000-0000-4000-8000-000000000001",version=None):
    body={"message":text,"request_id":request_id}
    if version is not None: body["expected_version"]=version
    return client.post(f"/api/sessions/{sid}/messages",json=body)
