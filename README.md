# Atlas - LangGraph Stateful Conversational Agent

Atlas is the second technical evaluation project, built for **L2-05: LangGraph-Based Stateful Conversational Agent**.

It demonstrates a stateful agent with an explicit graph, conditional intent routing, thread-based checkpointing, and a human approval step. The backend uses FastAPI and LangGraph. The browser interface shows the conversation, the current intent, and the graph transitions so the design can be demonstrated clearly in an interview.

The default model provider is Cloudflare Workers AI. No local model is used.

## Live demo

[Open Atlas on Vercel](https://langgraph-based-conversational-agen.vercel.app/)

## What the project demonstrates

- A LangGraph `StateGraph` with named nodes and conditional edges
- Explicit state for messages, intent, approval, response, and execution trace
- SQLite checkpoint persistence keyed by a stable `thread_id`
- Resumable human-in-the-loop approval with `interrupt()` and `Command(resume=...)`
- A pluggable hosted LLM adapter for Cloudflare Workers AI or OpenAI-compatible providers
- FastAPI endpoints for thread creation, messages, resume, snapshots, and health
- A responsive UI with a message composer, approval card, and live graph-state inspector

## Graph architecture

```mermaid
flowchart LR
    START --> ingest
    ingest --> classify
    classify -->|answer or plan| respond
    classify -->|approval intent| approval[Human approval interrupt]
    approval --> respond
    respond --> END
```

The graph has four nodes:

1. **Ingest** records that a new turn entered the graph.
2. **Classify** routes the request to `answer`, `plan`, or `approval` using a small deterministic intent policy.
3. **Approval** pauses the graph when a request looks like an external action. The client receives the interrupt payload and must approve or deny it.
4. **Respond** uses the configured hosted LLM to generate the answer. A denied action receives a safe explanation without an external side effect.

The `approval` node is reached through a conditional edge. The graph resumes from the same checkpoint when the client posts a decision with the same thread ID.

## State schema

`backend/atlas/state.py` defines the shared `AgentState`:

| Field | Purpose |
| --- | --- |
| `user_input` | Current user turn |
| `messages` | Conversation history, merged with LangGraph's message reducer |
| `intent` | `answer`, `plan`, or `approval` |
| `approval` | Human decision for an approval route |
| `approval_note` | Optional note supplied during resume |
| `response` | Latest assistant response |
| `trace` | State-transition messages shown in the UI |
| `error` | Reserved field for graph-level error reporting |

## Persistence and resumability

`AgentRuntime` creates a `SqliteSaver` and compiles the graph with that checkpointer. Every invocation uses:

```python
{"configurable": {"thread_id": thread_id}}
```

The thread ID is the cursor for a conversation. Reusing it loads the saved state. A new ID starts a new thread. When `interrupt()` pauses the approval node, the checkpoint stores the graph position and state. The resume endpoint invokes `Command(resume={"approved": ..., "note": ...})` with the same ID.

The default local checkpoint file is stored in the operating system temporary directory. Set `CHECKPOINT_DB=data/agent.sqlite` in `.env` when you want the SQLite file inside the project. For a multi-instance production service, replace SQLite with a shared Postgres checkpointer.

## API

### `GET /api/health`

Returns the runtime status and configured provider.

### `POST /api/threads`

Creates a new thread.

```json
{"thread_id":"a stable UUID","status":"ready"}
```

### `POST /api/threads/{thread_id}/messages`

Starts a graph run.

```json
{"message":"Explain why checkpoints matter."}
```

The response includes the current state, messages, intent, trace, and status. An approval route returns `status: "awaiting_approval"` and an `interrupt` object.

The browser adds `?stream=true` to messages and resume requests. Each newline-delimited JSON event contains a text delta and the formatted reply so far, a final result, or an error. The server renders Markdown with raw HTML and images disabled. The graph stores the completed answer in the thread checkpoint.

Drag workflow blocks or focus them and use the arrow keys. The browser remembers the layout. **Reset layout** restores the original positions. Moving blocks only changes the diagram. The backend still chooses the route.

### `POST /api/threads/{thread_id}/resume`

Resumes a paused approval node.

```json
{"approved":true,"note":"Approved during the interview demo."}
```

### `GET /api/threads/{thread_id}`

Reads the latest checkpointed state for a thread.

FastAPI also exposes interactive API documentation at `/docs` while the server is running.

## Design decisions

- **Deterministic routing:** Intent classification is deliberately small and inspectable for the evaluation. The final answer still uses the hosted LLM.
- **Explicit state:** The shared `AgentState` makes every important value visible to nodes, the API, and the UI.
- **SQLite checkpoints:** SQLite gives a real persistent checkpoint store for a local demonstration without introducing a database service. A shared database is the next production step.
- **Human approval:** The interrupt payload is JSON-serializable and includes the requested action. The resume request is explicit and tied to the same thread.
- **Provider boundary:** Only `build_llm()` knows the provider details. The graph can use Cloudflare Workers AI or an OpenAI-compatible hosted model.
- **Interface.** The workflow sits beside the conversation. Purple lines show the latest route. An amber node marks a pending decision. Open **Run trace** to see the execution history and full checkpoint ID. On phones, switch between **Chat** and **Workflow**. Design Master MCP provided references for the canvas, chat, and approval controls.

## Project structure

```text
L2-05/
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── __init__.py
│   ├── test_graph.py
│   └── atlas/
│       ├── __init__.py
│       ├── graph.py
│       ├── state.py
│       ├── llm.py
│       └── settings.py
├── frontend/
│   ├── index.html
│   ├── styles.css
│   ├── chat.js
│   └── workflow.js
├── docs/
│   ├── architecture.md
│   └── sample_execution_trace.md
├── README.md
├── vercel.json
├── .env.example
├── .python-version
├── .gitignore
└── .vercelignore
```

### Backend

| File | Responsibility |
| --- | --- |
| `backend/main.py` | FastAPI entry point; routes, request validation, and static UI serving |
| `backend/requirements.txt` | Pinned Python dependencies |
| `backend/__init__.py` | Marks the backend package |
| `backend/test_graph.py` | Provider-free graph and approval smoke test using a fake LLM |
| `backend/atlas/__init__.py` | Marks the Atlas package |
| `backend/atlas/graph.py` | LangGraph `StateGraph`, nodes, routing, runtime, and checkpointing |
| `backend/atlas/state.py` | Shared `AgentState` TypedDict schema |
| `backend/atlas/llm.py` | Provider boundary behind `build_llm()` for Cloudflare and OpenAI-compatible models |
| `backend/atlas/settings.py` | Environment and checkpoint configuration |

### Frontend

| File | Responsibility |
| --- | --- |
| `frontend/index.html` | Chat, workflow map, and execution history markup |
| `frontend/styles.css` | Responsive layout and light/dark theme styles |
| `frontend/chat.js` | API client, messages, approval card, trace rendering, and UI state |
| `frontend/workflow.js` | Draggable workflow map with saved node positions |

### Docs

| File | Purpose |
| --- | --- |
| `docs/architecture.md` | Runtime boundaries and routing policy notes |
| `docs/sample_execution_trace.md` | Example normal and approval-path traces |

### Project root

| File | Purpose |
| --- | --- |
| `README.md` | Project documentation |
| `vercel.json` | `@vercel/python` build and catch-all route to `backend/main.py` |
| `.env.example` | Environment variable template |
| `.python-version` | Pins Python 3.12 for builds |
| `.gitignore` | Keeps `.env`, virtual environments, checkpoints, caches, and screenshots out of Git |
| `.vercelignore` | Excludes local environment files, caches, SQLite data, and docs from deployment |
