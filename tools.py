import os
import httpx

BOOKSHELF_API_URL = os.environ.get("BOOKSHELF_API_URL", "http://localhost:8010")

# ---------------------------------------------------------------------------
# Tool schemas
#
# This list is passed directly to the Claude API. Each entry tells Claude:
#   - name:         what to call the tool (must match the key you dispatch on)
#   - description:  when and why to use it — Claude's only guide for deciding
#                   whether to call this tool. Write it like documentation for
#                   a teammate who has never seen your codebase.
#   - input_schema: a JSON Schema object describing the arguments Claude must
#                   provide when calling the tool. Claude uses this to know
#                   what fields to fill in and what types they must be.
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "search_books_metadata",
        "description": (
            "Search the book catalog by keyword. Matches against title and author. "
            "Use this to find books relevant to a topic or written by a specific author. "
            "Returns a list of matching books with their metadata (title, author, year, genre, etc.)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search term. Case-insensitive, partial match.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of results to return. Defaults to 10.",
                },
            },
            "required": ["query"],
        },
    }
]


# ---------------------------------------------------------------------------
# Execution functions
#
# These are called by YOUR code — not by Claude. Claude only produces a
# tool_use block that says "call search_books_metadata with these arguments".
# It's your agent loop that reads that block and calls this function.
# ---------------------------------------------------------------------------

def search_books_metadata(query: str, limit: int = 10) -> list[dict]:
    """Hit the bookshelf REST API and return matching books."""
    response = httpx.get(
        f"{BOOKSHELF_API_URL}/books",
        params={"q": query, "limit": limit},
    )
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Dispatcher
#
# A single entry point for the agent loop to call. Maps a tool name (string)
# to its execution function. As we add more tools in later phases, we add
# entries here — the loop itself never needs to change.
# ---------------------------------------------------------------------------

def execute(tool_name: str, tool_input: dict):
    if tool_name == "search_books_metadata":
        return search_books_metadata(**tool_input)
    raise ValueError(f"Unknown tool: {tool_name!r}")
