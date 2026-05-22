# Bookshelf Agent

A CLI research agent that answers questions about your book library using the Anthropic SDK and client-defined tool use.

Built as a learning project to explore agentic loops and tool use — the agent autonomously decides which tools to call, in what order, and when it has enough information to answer.

**Depends on:** [bookshelf](../bookshelf) — the REST API must be running on port 8010.

---

## Usage

```bash
python agent.py "What books do you have about anxiety?"
python agent.py "Find books by Wendy Suzuki"
```

---

## Setup

```bash
pyenv activate claude
pip install -r requirements.txt
```

Copy your Anthropic API key into `.env` (git-ignored):

```
ANTHROPIC_API_KEY=sk-ant-...
```

Start the bookshelf REST API first:

```bash
cd ../bookshelf
python main.py
```

---

## Architecture

```
agent.py        ← agentic loop (call Claude → handle tool_use → feed result back → repeat)
tools.py        ← tool schemas (definitions passed to Claude) + execution functions
```

The agent owns the loop. Claude decides which tools to call based on tool descriptions alone.

---

## How it works

### The two parts of tool use

Tool use has two completely separate parts that are easy to conflate:

**1. The schema** — a JSON object that describes the tool *to Claude*. Claude reads the `description` to decide when to call the tool, and reads `input_schema` to know what arguments to fill in. This is defined in `tools.py` as the `TOOLS` list.

**2. The execution function** — plain Python that runs when Claude decides to call the tool. Claude never sees this code. It lives alongside the schema in `tools.py` but is only called by your loop in `agent.py`.

### The message array

The message array is the full conversation history sent to Claude on every API call. It grows with each iteration:

```
[
  {role: "user",      content: "your question"},         ← you start here
  {role: "assistant", content: [tool_use block]},        ← Claude calls a tool
  {role: "user",      content: [tool_result block]},     ← you return the result
  {role: "assistant", content: [text block]},            ← Claude gives final answer
]
```

Note that tool results are sent as `"user"` role messages. This is because the API only has two roles — `"assistant"` (Claude) and `"user"` (everything else, including tool results).

### The loop

```
1. Build messages = [{role: "user", content: question}]
2. Call Claude API with messages + tool schemas
3. Check stop_reason:
   - "tool_use"  → Claude wants a tool. Execute it, append both
                   Claude's response and your tool_result to messages. Loop.
   - "end_turn"  → Claude is done. Extract and return the text block.
```

### The tool_use block

When Claude calls a tool, its response contains a `tool_use` block with three fields:

```json
{
  "type": "tool_use",
  "id":   "toolu_01XYZ...",
  "name": "search_books_metadata",
  "input": { "query": "anxiety" }
}
```

- `id` — a unique identifier you **must** echo back in the `tool_result`. This is how Claude matches results to calls.
- `name` — which tool to call. Your dispatcher in `tools.py` maps this to the actual Python function.
- `input` — the arguments Claude chose, shaped by `input_schema`.

### The tool_result block

After executing the tool, you wrap the result in a `tool_result` block and append it as a new `"user"` message:

```json
{
  "type": "tool_result",
  "tool_use_id": "toolu_01XYZ...",
  "content": "[{...serialized result...}]"
}
```

`tool_use_id` must exactly match the `id` from the `tool_use` block. `content` is a string — serialize the result to JSON before sending it.

---

## Phases

### Phase 1 — Bare minimum loop ✓
Single tool (`search_books_metadata`). Goal: understand the raw `tool_use` / `tool_result` message structure and how the loop runs.

> Note: the original plan named `search_book_contents` (vector search) here, but that requires ChromaDB access which isn't exposed over HTTP. `search_books_metadata` teaches identical loop mechanics using the existing REST API.

### Phase 2 — Multi-tool agent
All 4 tools: `search_books_metadata`, `list_books`, `get_book`, `search_book_contents`. Goal: watch Claude chain tools autonomously and see how it decides between them.

### Phase 3 — Production-quality agent ✓
Cited answers, edge case handling, structured output.

### Phase 4 — Web UI with streaming (current)
A persistent, interactive agent served over HTTP with a browser chat UI.

```bash
python web_server.py
# open http://localhost:8011
```

**What's new over the CLI agent:**

**Streaming** — the CLI agent (`agent.py`) blocks until the full answer is ready, then prints it. The web agent uses `AsyncAnthropic` and streams tokens to the browser as they arrive via Server-Sent Events (SSE). Claude's response appears word by word in real time.

**Sessions** — the CLI agent is stateless; each run starts fresh. The web server keeps a `sessions` dict mapping a session ID (stored in the browser's `localStorage`) to a `messages` list. Conversation history persists across multiple questions until you start a new chat.

**Async** — `agent.py` uses the synchronous `anthropic.Anthropic()` client. `web_server.py` uses `anthropic.AsyncAnthropic()` so streaming doesn't block the server's event loop. Tool execution (which uses `httpx`, a sync library) is offloaded to a thread pool via `asyncio.to_thread()`.

**Architecture:**

```
Browser (chat UI — static/index.html)
    ↕  POST /chat/{session_id}  (SSE stream)
web_server.py  (FastAPI — sessions, async streaming loop)
    ↕  Python import
tools.py  (tool schemas + execution functions — unchanged)
    ↕  HTTP
bookshelf REST API  (port 8010)
    ↕  disk
ChromaDB + SQLite
```

**SSE event types the server sends to the browser:**

| Event type | When | Payload |
|---|---|---|
| `text` | Each streamed token from Claude | `{content: "..."}` |
| `tool_call` | Claude invokes a tool | `{name: "search_book_contents", input: {...}}` |
| `tool_result` | Tool execution completes | `{name: "...", is_error: bool}` |
| `done` | Agent finished | — |
| `error` | Unexpected stop or max iterations | `{content: "..."}` |

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required. Set in `.env`. |
| `BOOKSHELF_API_URL` | `http://localhost:8010` | Base URL of the bookshelf REST API. |
| `MODEL` | `claude-sonnet-4-6` | Claude model to use. |
| `MAX_ITERATIONS` | `10` | Max tool-call rounds before the agent stops. |
| `PORT` | `8011` | Port the web server listens on. |
