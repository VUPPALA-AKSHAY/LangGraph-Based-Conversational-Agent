/* Runs the Atlas chat: messages, streaming, approval flow and theme. */
const $ = (id) => document.getElementById(id);
let threadId = "";
function updateThemeLabel() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  $("theme").title = "Switch to " + next + " mode";
  $("theme").setAttribute("aria-label", $("theme").title);
}
updateThemeLabel();
$("theme").onclick = () => {
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("atlas.theme", root.dataset.theme); } catch {}
  updateThemeLabel();
};
let busy = false;
let current;
function showMap(open) {
  document.body.classList.toggle("show-map", open);
  $("chat-tab").setAttribute("aria-pressed", !open);
  $("map-tab").setAttribute("aria-pressed", open);
}
$("map-tab").onclick = () => showMap(true);
$("chat-tab").onclick = () => showMap(false);
$("toggle").onclick = () => {
  const open = $("events").hidden;
  $("events").hidden = !open;
  $("toggle").setAttribute("aria-expanded", open);
  $("toggle").firstChild.textContent = open ? "Show graph " : "Run trace ";
};
const emptyState = $("empty-state");

function setStatus(text = "") { $("status").textContent = text; }

function message(role, content, typing = false, html) {
  const item = document.createElement("article");
  item.className = `message ${role === "human" ? "user" : "ai"}`;
  const head = document.createElement("div");
  head.className = "message-head";
  head.textContent = role === "human" ? "You" : "Atlas";
  const body = document.createElement("div");
  body.className = "message-body";
  if (typing) {
    const dots = document.createElement("span");
    dots.className = "typing";
    dots.innerHTML = "<i></i><i></i><i></i>";
    body.append(dots);
  } else if (role !== "human" && html !== undefined) {
    body.innerHTML = html; // Server Markdown renderer escapes raw HTML.
  } else {
    body.textContent = typeof content === "string" ? content : JSON.stringify(content);
  }
  item.append(head, body);
  $("feed").append(item);
}

function renderTrace(trace) {
  const list = $("trace");
  list.replaceChildren();
  if (!trace.length) {
    const empty = document.createElement("li");
    empty.className = "trace-empty";
    const marker = document.createElement("span");
    marker.className = "trace-marker";
    marker.textContent = "…";
    const copy = document.createElement("div");
    copy.className = "trace-copy";
    const title = document.createElement("strong");
    title.textContent = "Waiting for the first turn";
    const hint = document.createElement("span");
    hint.textContent = "Send a message and the graph transitions will appear here.";
    copy.append(title, hint);
    empty.append(marker, copy);
    list.append(empty);
    return;
  }
  for (const [index, step] of trace.entries()) {
    const [node, ...parts] = step.split(":");
    const item = document.createElement("li");
    item.className = "trace-step";
    item.dataset.node = node.trim();
    const marker = document.createElement("span");
    marker.className = "trace-marker";
    marker.textContent = String(index + 1).padStart(2, "0");
    const copy = document.createElement("div");
    copy.className = "trace-copy";
    const title = document.createElement("strong");
    title.textContent = node.trim().replace(/^\w/, letter => letter.toUpperCase());
    const detail = document.createElement("span");
    detail.textContent = parts.join(":").trim();
    copy.append(title, detail);
    item.append(marker, copy);
    list.append(item);
  }
}

function render(data, pending = false) {
  if (!pending) current = data;
  $("feed").replaceChildren();
  const messages = data?.messages || [];
  if (!messages.length && !pending) $("feed").append(emptyState);
  for (const item of messages) message(item.role, item.content, false, item.html);
  if (pending) { message("human", $("message").value); message("ai", "", true); }
  $("feed").scrollTop = $("feed").scrollHeight;
  $("thread-id").textContent = data?.thread_id?.slice(0,8) || "starting...";
  $("checkpoint-thread").textContent = data?.thread_id || "No thread yet";
  $("intent").textContent = data?.intent || "Waiting for input";
  const trace = data?.trace || [];
  $("trace-count").textContent = trace.length;
  renderTrace(trace);
  const waiting = data?.status === "awaiting_approval" || Boolean(data?.interrupt);
  const turn = trace.slice(Math.max(0, trace.findLastIndex(step => step.startsWith("ingest"))));
  const visited = id => turn.some(step => step.split(":")[0] === id);
  const gated = waiting || visited("approval");
  const directRoute = !gated && visited("respond");
  for (const id of ["ingest", "classify", "approval", "respond"]) {
    $(id).classList.toggle("used", visited(id));
  }
  $("direct").classList.toggle("used", directRoute);
  $("start").classList.toggle("used", visited("classify"));
  $("to-direct").classList.toggle("used", directRoute);
  $("gate").classList.toggle("used", gated);
  $("from-direct").classList.toggle("used", directRoute);
  $("finish").classList.toggle("used", gated && visited("respond"));
  $("approval").classList.toggle("waiting", waiting);
  $("map-tab").textContent = waiting ? "Workflow · Paused" : "Workflow";
  $("state-pill").textContent = pending ? "Running" : waiting ? "Awaiting approval" : trace.length ? "Completed" : "Ready";
  $("state-pill").classList.toggle("waiting", waiting);
  $("approval-card").hidden = !waiting;
  if (waiting && data.interrupt) {
    $("approval-title").textContent = data.interrupt.title || "Approval required";
    $("approval-message").textContent = data.interrupt.message || "A human decision is required to continue.";
    $("approval-request").textContent = data.interrupt.request || "No request supplied.";
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || "The agent request failed.");
  return data;
}

async function newThread() {
  const data = await api("/api/threads", { method: "POST", body: "{}" });
  threadId = data.thread_id;
  render({ thread_id: threadId, trace: [], messages: [] });
  $("message").value = ""; autoGrow(); showMap(false); setStatus();
}

async function streamTurn(action, payload) {
  const response = await fetch(`/api/threads/${threadId}/${action}?stream=true`, {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)
  });
  if (!response.ok) throw new Error((await response.json()).detail || "Request failed");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const feed = $("feed");
  const reply = feed.lastElementChild.querySelector(".message-body");
  let buffer = "";
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) throw new Error("Connection closed before the reply finished.");
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.error) throw new Error(event.error);
        if (event.result) return event.result;
        const follow = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 50;
        reply.innerHTML = event.html;
        const walker = document.createTreeWalker(reply, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          const node = walker.currentNode;
          if (!node.parentElement.closest("pre,code")) {
            node.data = node.data.replace(/(^|\s)\*{1,2}(?=\S|$)|\*{1,2}$/g, "$1");
          }
        }
        $("state-pill").textContent = "Responding";
        if (follow) feed.scrollTop = feed.scrollHeight;
      }
    }
  } finally { reader.releaseLock(); }
}

async function send(event) {
  event.preventDefault();
  const input = $("message");
  const value = input.value.trim();
  if (!value || busy || !threadId) return;
  busy = true; $("send").disabled = true; input.readOnly = true; setStatus();
  $("new-thread").disabled = true;
  render(current, true);
  try {
    const result = await streamTurn("messages", {message: value});
    input.value = ""; autoGrow(); render(result); setStatus("");
  } catch (error) { render(current); setStatus(error.message); }
  finally { busy = false; $("new-thread").disabled = false; $("send").disabled = false; input.readOnly = false; input.focus(); }
}

async function resume(approved) {
  if (busy) return;
  busy = true; $("new-thread").disabled = true; $("approve").disabled = true; $("deny").disabled = true; setStatus(approved ? "Resuming after approval..." : "Recording the denial...");
  message("ai", "", true);
  $("feed").scrollTop = $("feed").scrollHeight;
  $("approval-card").hidden = true;
  $("message").readOnly = true;
  $("send").disabled = true;
  setStatus();
  try {
    render(await streamTurn("resume", {approved, note: "Decision made in the Atlas UI."}));
  } catch (error) { render(current); setStatus(error.message); }
  finally { busy = false; $("message").readOnly = false; $("send").disabled = false; $("new-thread").disabled = false; $("approve").disabled = false; $("deny").disabled = false; }
}

function autoGrow() { const input = $("message"); input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 150)}px`; $("character-count").textContent = `${input.value.length} / 4000`; }

$("composer").addEventListener("submit", send);
$("message").addEventListener("input", autoGrow);
$("message").addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); $("composer").requestSubmit(); } });
$("approve").addEventListener("click", () => resume(true));
$("deny").addEventListener("click", () => resume(false));
$("new-thread").addEventListener("click", () => newThread().catch((error) => setStatus(error.message)));
document.querySelectorAll(".suggestion").forEach((button) => button.addEventListener("click", () => { $("message").value = button.dataset.prompt; autoGrow(); $("message").focus(); }));
api("/api/health").then(() => {
  $("health-label").textContent = "Online";
  $("health-label").classList.add("online");
}).catch(() => { $("health-label").textContent = "Offline"; });
newThread().catch((error) => setStatus(error.message));
