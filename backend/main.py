"""FastAPI application: thread endpoints, streamed replies and static UI."""
from pathlib import Path
import asyncio
import json
from fastapi.responses import StreamingResponse
from markdown_it import MarkdownIt
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

try:
    from .atlas.graph import AgentRuntime
    from .atlas.settings import setting
except ImportError:
    from atlas.graph import AgentRuntime
    from atlas.settings import setting


MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class MessageRequest(BaseModel):
    message: MessageText


class ResumeRequest(BaseModel):
    approved: bool
    note: str = Field(default="", max_length=500)


app = FastAPI(title="Atlas Stateful Agent", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
runtime = AgentRuntime()
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"

markdown = MarkdownIt("commonmark", {"html": False}).disable("image").enable("table")


def stream_response(thread_id, request):
    async def events():
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue()

        def run():
            try:
                for event in runtime.stream_turn(thread_id, request.model_dump()):
                    loop.call_soon_threadsafe(queue.put_nowait, event)
            except Exception:
                loop.call_soon_threadsafe(queue.put_nowait, {"error": "Reply interrupted. Please retry."})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        worker = asyncio.create_task(asyncio.to_thread(run))
        text = ""
        while (event := await queue.get()) is not None:
            if "delta" in event:
                text += event["delta"]
                event["html"] = markdown.render(text)
            if "result" in event:
                for item in event["result"]["messages"]:
                    if item["role"] != "human":
                        item["html"] = markdown.render(str(item["content"]))
            yield json.dumps(event) + "\n"
        await worker

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/health")
def health():
    return {"status": "ok", "graph": "ready", "provider": setting("LLM_PROVIDER", "cloudflare")}


@app.post("/api/threads")
def create_thread():
    return {"thread_id": str(uuid4()), "status": "ready"}


@app.get("/api/threads/{thread_id}")
def get_thread(thread_id: str):
    return runtime.snapshot(thread_id)


@app.post("/api/threads/{thread_id}/messages")
def send_message(thread_id: str, request: MessageRequest, stream: bool = False):
    if stream:
        return stream_response(thread_id, request)
    try:
        return runtime.send(thread_id, request.message)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The agent could not complete this turn.") from exc


@app.post("/api/threads/{thread_id}/resume")
def resume_thread(thread_id: str, request: ResumeRequest, stream: bool = False):
    try:
        snapshot = runtime.snapshot(thread_id)
        if not snapshot.get("interrupt"):
            raise HTTPException(status_code=409, detail="This thread is not waiting for approval.")
        if stream:
            return stream_response(thread_id, request)
        return runtime.resume(thread_id, request.approved, request.note)
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The agent could not resume this turn.") from exc


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
