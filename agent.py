"""Phase 1 — bare-minimum agentic loop with a single tool.

Goal: understand what tool_use and tool_result actually look like in the
message array, and how the loop runs until Claude signals it is done.

Run:
    python agent.py "What books do you have about anxiety?"
    python agent.py "Find books by Wendy Suzuki"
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
        # We pass:
        #   model    — which Claude model to use
        #   max_tokens — cap on Claude's response length
        #   tools    — the list of tool schemas from tools.py. This is how
        #              Claude learns what tools exist and when to use them.
        #   messages — the full conversation history so far
        # ------------------------------------------------------------------
        response = client.messages.create(
            model=MODEL,
            max_tokens=1024,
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

                # Call the actual Python function.
                result = execute(block.name, block.input)

                print(f"\nTool result ({len(result)} item(s)):")
                print(json.dumps(result, indent=4)[:600])  # truncate long output

                # Each result must be wrapped in a tool_result block that
                # references the tool_use id. This is how Claude knows which
                # call produced which result.
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,   # must match the tool_use id exactly
                    "content": json.dumps(result),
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
        question = "What books do you have about anxiety?"

    print(f"Question: {question}")
    answer = run(question)
    print(f"\n{'='*60}")
    print("FINAL ANSWER")
    print('='*60)
    print(answer)
