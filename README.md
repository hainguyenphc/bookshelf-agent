# Bookshelf Agent

A CLI research agent that answers questions about your book library using the Anthropic SDK and client-defined tool use.

Built as a learning project to explore agentic loops and tool use — the agent autonomously decides which tools to call, in what order, and when it has enough information to answer.

**Depends on:** [bookshelf](../bookshelf) — the MCP server and REST API must be accessible.

---

## Usage

```bash
python agent.py "What do my books say about managing stress and building resilience?"
```

---

## Setup

```bash
pyenv activate claude
pip install -r requirements.txt
```

Set your Anthropic API key:

```bash
export ANTHROPIC_API_KEY=sk-...
```

---

## Architecture

```
agent.py        ← agentic loop (call Claude → handle tool_use → feed result back → repeat)
tools.py        ← tool schemas (definitions passed to Claude) + execution functions
```

The agent owns the loop. Claude decides which tools to call based on tool descriptions alone.

---

## Phases

### Phase 1 — Bare minimum loop
Single tool (`search_book_contents`). Goal: understand the raw `tool_use` / `tool_result` message structure.

### Phase 2 — Multi-tool agent
All 4 tools: `search_books_metadata`, `list_books`, `get_book`, `search_book_contents`. Goal: watch Claude chain tools autonomously.

### Phase 3 — Production-quality agent
Max iterations guard, per-turn logging, cited answers, edge case handling.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required. Your Anthropic API key. |
| `BOOKSHELF_API_URL` | `http://localhost:8010` | Base URL of the bookshelf REST API. |
| `MODEL` | `claude-sonnet-4-6` | Claude model to use. |
| `MAX_ITERATIONS` | `10` | Max tool-call rounds before the agent stops. |
| `PORT` | `8011` | Port this agent's server listens on (Phase 3). |
