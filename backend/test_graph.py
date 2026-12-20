"""Smoke tests for graph routing, approval resume and streaming."""
from langchain_core.messages import AIMessage
from fastapi.testclient import TestClient

from backend.main import app, runtime


class FakeLLM:
    def stream(self, messages):
        yield AIMessage(content="### Hello\n\n- **First**")
        yield AIMessage(content="\n- <script>alert(1)</script>")

    def invoke(self, messages):
        return AIMessage(content=f"Test response for: {messages[-1].content}")


def test_graph_routes_and_resumes_human_approval():
    runtime._llm = FakeLLM()
    client = TestClient(app)
    thread_id = client.post("/api/threads").json()["thread_id"]

    normal = client.post(f"/api/threads/{thread_id}/messages", json={"message": "Explain checkpointing."})
    assert normal.status_code == 200
    assert normal.json()["status"] == "completed"
    assert normal.json()["intent"] == "answer"

    approval = client.post(f"/api/threads/{thread_id}/messages", json={"message": "Deploy the current project."})
    assert approval.status_code == 200
    assert approval.json()["status"] == "awaiting_approval"
    assert approval.json()["interrupt"]["kind"] == "human_approval"

    resumed = client.post(
        f"/api/threads/{thread_id}/resume",
        json={"approved": False, "note": "Not today."},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert "denied" in resumed.json()["response"]

    snapshot = client.get(f"/api/threads/{thread_id}").json()
    assert len(snapshot["messages"]) == 4


def test_stream():
    import json
    runtime._llm = FakeLLM()
    client = TestClient(app)
    path = "/api/threads/" + client.post("/api/threads").json()["thread_id"]

    def events(action, **payload):
        response = client.post(path + "/" + action + "?stream=true", json=payload)
        return [json.loads(line) for line in response.iter_lines()]

    normal = events("messages", message="Explain checkpoints")
    assert len(normal) == 3, normal
    assert "<strong>First</strong>" in normal[0]["html"]
    assert "<script>" not in normal[1]["html"]
    assert normal[-1]["result"]["response"] == normal[0]["delta"] + normal[1]["delta"]
    assert events("messages", message="Deploy now")[0]["result"]["interrupt"]
    assert events("resume", approved=True)[-1]["result"]["status"] == "completed"
