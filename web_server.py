"""Phase 4 — web server with streaming chat UI.

Serves a browser-based chat interface backed by an async agentic loop.
Conversation history persists in memory across questions within a session.

Run:
    python web_server.py
    open http://localhost:8011
"""

import asyncio
import json
import os
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse

from tools import TOOLS, execute
from agent import MAX_ITERATIONS, MODEL, SYSTEM_PROMPT

load_dotenv()

app = FastAPI()

# ---------------------------------------------------------------------------
# AsyncAnthropic client
#
# agent.py uses anthropic.Anthropic() — the synchronous client. That works
# fine for a CLI script where blocking is acceptable.
#
# A web server handles many requests concurrently on a single event loop.
# If we used the sync client here, streaming a response would block the
# entire server — no other request could be served while Claude is thinking.
#
# AsyncAnthropic() is the async counterpart: it has the same API but returns
# awaitables, so FastAPI can interleave multiple streaming responses without
# blocking.
# ---------------------------------------------------------------------------
async_client = anthropic.AsyncAnthropic()

# ---------------------------------------------------------------------------
# Session store
#
# A session is just a messages list — the same structure agent.py builds
# turn by turn. Keyed by a UUID the browser generates and stores in
# localStorage. Sessions live for the lifetime of the server process.
# ---------------------------------------------------------------------------
sessions: dict[str, list] = {}

_HERE = Path(__file__).parent


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    """Serve the chat UI."""
    return HTMLResponse((_HERE / "static" / "index.html").read_text())


@app.post("/chat/{session_id}")
async def chat(session_id: str, request: Request):
    """Accept a question and stream the agent's response as SSE.

    The browser connects with a POST (not GET) so the message body can be
    JSON. We return a StreamingResponse with media_type text/event-stream —
    the SSE format the browser's ReadableStream reader expects.
    """
    body = await request.json()
    question = body["message"]

    # Get or create the session's message history.
    if session_id not in sessions:
        sessions[session_id] = []
    messages = sessions[session_id]
    messages.append({"role": "user", "content": question})

    return StreamingResponse(
        _run_stream(messages),
        media_type="text/event-stream",
        # Cache-Control: no-cache prevents proxies from buffering the stream.
        # X-Accel-Buffering: no disables nginx's response buffering if present.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.delete("/session/{session_id}")
def clear_session(session_id: str):
    """Clear the message history for a session (new chat button)."""
    sessions.pop(session_id, None)
    return {"cleared": True}


# ---------------------------------------------------------------------------
# Streaming agentic loop
# ---------------------------------------------------------------------------

def _sse(data: dict) -> str:
    """Serialize a dict as a single SSE data line."""
    return f"data: {json.dumps(data)}\n\n"


async def _run_stream(messages: list):
    """Async agentic loop that yields SSE events.

    Mirrors the logic in agent.py but with two key differences:
      1. Uses async with / async for to stream tokens without blocking.
      2. Wraps synchronous execute() in asyncio.to_thread() so httpx calls
         don't block the event loop while waiting for the bookshelf API.

    The loop runs until Claude signals end_turn, hits MAX_ITERATIONS, or
    encounters an unexpected stop_reason.
    """
    for _ in range(MAX_ITERATIONS):

        # ------------------------------------------------------------------
        # Open a streaming request to Claude.
        #
        # async with: establishes the connection and keeps it open.
        # stream.text_stream: async iterator that yields text tokens as they
        #   arrive — before the full response is complete. Tool use blocks
        #   are NOT part of text_stream; they appear only in the final message.
        # stream.get_final_message(): waits for the stream to close, then
        #   returns the complete Message object (all content blocks +
        #   stop_reason). Must be called inside the `async with` block.
        # ------------------------------------------------------------------
        async with async_client.messages.stream(
            model=MODEL,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        ) as stream:
            async for text in stream.text_stream:
                yield _sse({"type": "text", "content": text})

            final = await stream.get_final_message()

        # Append Claude's full response (text + any tool_use blocks) to the
        # session history so the next iteration has the complete context.
        messages.append({"role": "assistant", "content": final.content})

        # ------------------------------------------------------------------
        # Case 1: Claude is done — signal the browser and stop.
        # ------------------------------------------------------------------
        if final.stop_reason == "end_turn":
            yield _sse({"type": "done"})
            return

        # ------------------------------------------------------------------
        # Case 2: Claude wants to call tools.
        #
        # Notify the browser about each tool call so the UI can show
        # "Searching library…" indicators. Execute the tools, collect
        # results, and loop — Claude will read them on the next iteration.
        # ------------------------------------------------------------------
        if final.stop_reason == "tool_use":
            tool_results = []

            for block in final.content:
                if block.type != "tool_use":
                    continue

                yield _sse({"type": "tool_call", "name": block.name, "input": block.input})

                try:
                    # execute() calls httpx.get() — synchronous I/O.
                    # asyncio.to_thread() runs it in a thread pool so the
                    # event loop stays free to handle other requests.
                    result   = await asyncio.to_thread(execute, block.name, block.input)
                    is_error = False
                    content  = json.dumps(result)
                except Exception as exc:
                    is_error = True
                    content  = f"Tool error: {exc}"

                yield _sse({"type": "tool_result", "name": block.name, "is_error": is_error})

                tool_results.append({
                    "type":        "tool_result",
                    "tool_use_id": block.id,
                    "content":     content,
                    "is_error":    is_error,
                })

            messages.append({"role": "user", "content": tool_results})
            continue

        # Unexpected stop reason (max_tokens, stop_sequence, etc.)
        yield _sse({"type": "error", "content": f"Unexpected stop: {final.stop_reason}"})
        return

    yield _sse({"type": "error", "content": "Max iterations reached without a final answer."})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    PORT = int(os.environ.get("PORT", 8011))
    uvicorn.run("web_server:app", host="0.0.0.0", port=PORT, reload=True)
