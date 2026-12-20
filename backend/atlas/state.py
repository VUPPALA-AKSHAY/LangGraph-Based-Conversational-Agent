"""Agent state schema and message serialisation."""
import operator
from typing import Annotated, Any, Literal

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


Intent = Literal["answer", "plan", "approval"]


class AgentState(TypedDict, total=False):
    user_input: str
    messages: Annotated[list[BaseMessage], add_messages]
    intent: Intent
    approval: bool
    approval_note: str
    response: str
    trace: Annotated[list[str], operator.add]
    error: str


def serialise_message(message: BaseMessage) -> dict[str, Any]:
    return {"role": message.type, "content": message.content}
