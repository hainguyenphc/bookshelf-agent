"""Bookshelf research agent — agentic loop with client-defined tool use.

Phases:
  1 (tag: phase-1) — single tool, bare loop, learn message structure
  2 (tag: phase-2) — four tools, Claude chains them autonomously
  3 (current)      — system prompt, tool error handling, cited answers

Run:
    python agent.py "What do my books say about building resilience?"
    python agent.py "Compare what my books say about stress and anxiety"
"""

import json
import os
import sys

import anthropic
from dotenv import load_dotenv

from tools import TOOLS, execute

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()  # loads .env into os.environ before anything reads from it

MODEL          = os.environ.get("MODEL", "claude-sonnet-4-6")
MAX_ITERATIONS = int(os.environ.get("MAX_ITERATIONS", 10))

client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment


# ---------------------------------------------------------------------------
# System prompt
#
# A system prompt is a privileged instruction layer that sits above the
# conversation. Unlike messages, it is never part of the turn-by-turn history
# — it is passed as a separate `system` parameter to the API and persists
# for the entire session.
#
# It is Claude's behavioral contract: you define how it should reason, what
# format the answer should take, and what to do when it can't find something.
# Tool descriptions tell Claude WHAT tools exist; the system prompt tells
# Claude HOW to behave overall.
#
# Practical rule: if an instruction applies to every response (always cite
# sources, always be concise, always use markdown), put it in the system
# prompt. If it only applies to a specific tool call, put it in the tool
# description.
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a research assistant for a personal book library.

When answering questions:
- Always search the library before answering. Never answer from your own knowledge alone.
- Cite your sources. For every claim, reference the book title and author.
- If you quote or closely paraphrase a passage, include it as a blockquote.
- If you cannot find relevant information in the library, say so clearly — do not invent.
- Structure your answer with markdown headers when the response covers multiple points.
- Be concise. Prefer one well-cited paragraph over three vague ones."""


# ---------------------------------------------------------------------------
# The agentic loop
# ---------------------------------------------------------------------------

def run(question: str) -> str:
    # The messages array is the full conversation history we send to Claude on
    # every API call. We start with just the user's question.
    messages = [
        {"role": "user", "content": question}
    ]

    for iteration in range(1, MAX_ITERATIONS + 1):
        print(f"\n{'='*60}")
        print(f"ITERATION {iteration}")
        print(f"{'='*60}")
        print(f"Sending {len(messages)} message(s) to Claude...")

        # ------------------------------------------------------------------
        # API call
        #
        # Phase 3 adds two things compared to Phase 2:
        #   system     — the system prompt defined above. Passed as a
        #                dedicated parameter, not inside messages.
        #   max_tokens — increased from 1024 to 4096 to allow detailed
        #                cited answers without getting cut off mid-response.
        # ------------------------------------------------------------------
        response = client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        print(f"\nstop_reason : {response.stop_reason}")
        print(f"content blocks: {[block.type for block in response.content]}")

        # ------------------------------------------------------------------
        # Case 1: Claude is done.
        #
        # stop_reason == "end_turn" means Claude has enough information and
        # is returning a final text answer. We extract the text block and
        # return it.
        # ------------------------------------------------------------------
        if response.stop_reason == "end_turn":
            print("\nClaude finished. Extracting final answer...")
            for block in response.content:
                if block.type == "text":
                    return block.text
            return "(Claude returned no text)"

        # ------------------------------------------------------------------
        # Case 2: Claude wants to call a tool.
        #
        # stop_reason == "tool_use" means Claude's response contains one or
        # more tool_use blocks. Each block has:
        #   id    — a unique identifier we must echo back in tool_result
        #   name  — which tool to call (matches the "name" in our schema)
        #   input — the arguments Claude chose to pass (matches input_schema)
        # ------------------------------------------------------------------
        if response.stop_reason == "tool_use":
            # Step A: append Claude's response to the message history.
            # Claude's response is a list of content blocks — it may contain
            # both text blocks ("I'll search for that...") and tool_use blocks.
            # We must append the entire list as-is.
            messages.append({"role": "assistant", "content": response.content})

            # Step B: execute every tool Claude asked for and collect results.
            tool_results = []

            for block in response.content:
                if block.type != "tool_use":
                    continue  # skip any text blocks in this response

                print(f"\nTool call detected:")
                print(f"  name  : {block.name}")
                print(f"  id    : {block.id}")
                print(f"  input : {json.dumps(block.input, indent=4)}")

                # ----------------------------------------------------------
                # Tool error handling (new in Phase 3)
                #
                # In Phase 2 the execute() call was bare — any exception
                # (404, network timeout, bad arguments) would crash the loop.
                #
                # Phase 3 wraps it in try/except. On failure we build a
                # tool_result with is_error=True instead of crashing.
                #
                # The is_error flag tells Claude "this tool call failed".
                # Claude reads the error message and can adapt: retry with
                # different arguments, try a different tool, or tell the user
                # the information wasn't available.
                #
                # Without this, one bad tool call kills the entire agent.
                # With it, the agent degrades gracefully.
                # ----------------------------------------------------------
                try:
                    result   = execute(block.name, block.input)
                    is_error = False
                    content  = json.dumps(result)
                    print(f"\nTool result ({len(result)} item(s)):")
                    print(json.dumps(result, indent=4)[:600])
                except Exception as exc:
                    is_error = True
                    content  = f"Tool error: {exc}"
                    print(f"\nTool error: {exc}")

                # Each result must be wrapped in a tool_result block that
                # references the tool_use id. This is how Claude knows which
                # call produced which result.
                tool_results.append({
                    "type":        "tool_result",
                    "tool_use_id": block.id,   # must match the tool_use id exactly
                    "content":     content,
                    "is_error":    is_error,   # Phase 3: signals failure to Claude
                })

            # Step C: append all tool results as a new "user" turn.
            # This feels odd at first — why is the tool result a "user" message?
            # Because in the API's model, only two roles exist: "assistant"
            # (Claude) and "user" (everything else, including tool results).
            messages.append({"role": "user", "content": tool_results})

            # Loop back — Claude will now read the results and either call
            # more tools or produce its final answer.
            continue

        # ------------------------------------------------------------------
        # Unexpected stop reason (e.g. "max_tokens", "stop_sequence")
        # ------------------------------------------------------------------
        print(f"\nUnexpected stop_reason: {response.stop_reason!r}. Stopping.")
        break

    return "Agent stopped: max iterations reached without a final answer."


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    question = " ".join(sys.argv[1:]).strip()
    if not question:
        question = "What do my books say about building resilience under stress?"

    print(f"Question: {question}")
    answer = run(question)
    print(f"\n{'='*60}")
    print("FINAL ANSWER")
    print('='*60)
    print(answer)
