"""Builds the checkpointed LangGraph agent graph and its runtime."""
import sqlite3
import threading
from langgraph.config import get_stream_writer
from langchain_core.runnables import RunnableConfig
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .llm import build_llm
from .settings import checkpoint_path
from .state import AgentState, serialise_message


APPROVAL_WORDS = ("delete", "send", "publish", "deploy", "purchase", "email", "transfer")
PLAN_WORDS = ("plan", "steps", "roadmap", "design", "architect", "organize")


class AgentRuntime:
    """Builds one checkpointed graph and serialises SQLite access per process."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(checkpoint_path(), check_same_thread=False)
        self._checkpointer = SqliteSaver(self._connection)
        self._checkpointer.setup()
        self._llm = None
        self.graph = self._build_graph()

    def _model(self):
        if self._llm is None:
            self._llm = build_llm()
        return self._llm

    @staticmethod
    def _ingest(state: AgentState) -> dict[str, Any]:
        return {"trace": ["ingest: accepted the new user turn"]}

    @staticmethod
    def _classify(state: AgentState) -> dict[str, Any]:
        text = state.get("user_input", "").lower()
        if any(word in text for word in APPROVAL_WORDS):
            intent = "approval"
        elif any(word in text for word in PLAN_WORDS):
            intent = "plan"
        else:
            intent = "answer"
        return {"intent": intent, "trace": [f"classify: routed to {intent}"]}

    @staticmethod
    def _route_after_classify(state: AgentState) -> str:
        return "approval" if state.get("intent") == "approval" else "respond"

    @staticmethod
    def _approval(state: AgentState) -> dict[str, Any]:
        decision = interrupt({
            "kind": "human_approval",
            "title": "Approval required",
            "message": "This request sounds like an external action. Approve it to continue the demonstration.",
            "request": state.get("user_input", ""),
            "options": ["approve", "deny"],
        })
        approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
        note = decision.get("note", "") if isinstance(decision, dict) else ""
        return {
            "approval": approved,
            "approval_note": note,
            "trace": [f"approval: human {'approved' if approved else 'denied'} the request"],
        }

    @staticmethod
    def _route_after_approval(state: AgentState) -> str:
        return "respond"

    def _respond(self, state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        if state.get("intent") == "approval" and not state.get("approval", False):
            answer = "I did not continue because the human approval step was denied."
        else:
            system = SystemMessage(
                content=(
                    "You are Atlas, a concise technical planning assistant. "
                    "Answer directly in plain English. Default to under 150 words. "
                    "Use short paragraphs or a few Markdown bullets. Avoid reasoning labels, "
                    "repeated conclusions and unnecessary headings. Use relevant history. "
                    "Never claim that an external action happened."
                )
            )
            messages = [system, *state.get("messages", [])]
            if config["configurable"].get("stream_reply"):
                write = get_stream_writer()
                parts = []
                for chunk in self._model().stream(messages):
                    if chunk.text:
                        parts.append(chunk.text)
                        write(chunk.text)
                answer = "".join(parts).strip()
                if not answer:
                    raise RuntimeError("Empty model response")
            else:
                answer = str(self._model().invoke(messages).content).strip()
        return {"response": answer, "messages": [AIMessage(content=answer)], "trace": ["respond: generated the assistant reply"]}

    def _build_graph(self):
        builder = StateGraph(AgentState)
        builder.add_node("ingest", self._ingest)
        builder.add_node("classify", self._classify)
        builder.add_node("approval", self._approval)
        builder.add_node("respond", self._respond)
        builder.add_edge(START, "ingest")
        builder.add_edge("ingest", "classify")
        builder.add_conditional_edges("classify", self._route_after_classify, {"approval": "approval", "respond": "respond"})
        builder.add_conditional_edges("approval", self._route_after_approval, {"respond": "respond"})
        builder.add_edge("respond", END)
        return builder.compile(checkpointer=self._checkpointer)

    @staticmethod
    def _config(thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def send(self, thread_id: str, message: str) -> dict[str, Any]:
        with self._lock:
            result = self.graph.invoke(
                {"user_input": message, "messages": [HumanMessage(content=message)]},
                self._config(thread_id),
            )
        return self._result(thread_id, result)

    def resume(self, thread_id: str, approved: bool, note: str = "") -> dict[str, Any]:
        with self._lock:
            result = self.graph.invoke(
                Command(resume={"approved": approved, "note": note}),
                self._config(thread_id),
            )
        return self._result(thread_id, result)

    def stream_turn(self, thread_id, request):
        config = self._config(thread_id)
        config["configurable"]["stream_reply"] = True
        with self._lock:
            if "message" in request:
                text = request["message"]
                turn = {"user_input": text, "messages": [HumanMessage(content=text)]}
            else:
                turn = Command(resume=request)
            for part in self.graph.stream(turn, config, stream_mode="custom"):
                yield {"delta": part}
            result = self.snapshot(thread_id)
            if not result["interrupt"]:
                result["status"] = "completed"
            yield {"result": result}

    def snapshot(self, thread_id: str) -> dict[str, Any]:
        snapshot = self.graph.get_state(self._config(thread_id))
        values = snapshot.values or {}
        pending = [task.interrupts[0].value for task in snapshot.tasks if task.interrupts]
        return self._payload(thread_id, values, pending)

    def _result(self, thread_id: str, result: dict[str, Any]) -> dict[str, Any]:
        if "__interrupt__" in result:
            pending = [item.value for item in result["__interrupt__"]]
            return {**self.snapshot(thread_id), "status": "awaiting_approval", "interrupt": pending[0] if pending else None}
        return {**self.snapshot(thread_id), "status": "completed"}

    @staticmethod
    def _payload(thread_id: str, values: dict[str, Any], pending: list[Any] | None = None) -> dict[str, Any]:
        return {
            "thread_id": thread_id,
            "status": "awaiting_approval" if pending else "idle",
            "intent": values.get("intent"),
            "response": values.get("response"),
            "approval": values.get("approval"),
            "messages": [serialise_message(message) for message in values.get("messages", [])],
            "trace": values.get("trace", []),
            "interrupt": pending[0] if pending else None,
        }
