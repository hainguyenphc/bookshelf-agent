import os
import httpx

BOOKSHELF_API_URL = os.environ.get("BOOKSHELF_API_URL", "http://localhost:8010")

# ---------------------------------------------------------------------------
# Tool schemas
#
# Every entry in this list is a contract Claude reads before deciding what to
# do. The description is the most important field — it is Claude's only guide
# for choosing between tools. Be specific: describe WHEN to use the tool, not
# just what it does.
#
# input_schema follows JSON Schema. "required" lists the fields Claude must
# always provide. Fields outside "required" are optional and Claude will only
# include them when it judges them useful.
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "search_books_metadata",
        "description": (
            "Search the book catalog by keyword. Matches against title and author. "
            "Use this first when you need to find which books exist on a topic or by "
            "a specific author. Returns metadata only (title, author, year, genre) — "
            "no content. Follow up with search_book_contents to read what the books say."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search term. Case-insensitive, partial match against title and author.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of results to return. Defaults to 10.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_books",
        "description": (
            "Browse the full catalog with optional filters. Use this when you want to "
            "explore what books are available in a specific genre or language, or when "
            "you need a broad overview rather than a keyword search. "
            "Returns metadata only — no content."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "genre": {
                    "type": "string",
                    "description": "Exact match on genre (e.g. 'Psychology', 'Fiction').",
                },
                "language": {
                    "type": "string",
                    "description": "Exact match on language (e.g. 'English').",
                },
                "author": {
                    "type": "string",
                    "description": "Partial match on author name.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of results to return. Defaults to 20.",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_book",
        "description": (
            "Fetch the full metadata for a single book by its numeric ID. "
            "Use this when you already know the book's ID from a previous search "
            "and need its complete details."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "book_id": {
                    "type": "integer",
                    "description": "The numeric ID of the book.",
                },
            },
            "required": ["book_id"],
        },
    },
    {
        "name": "search_book_contents",
        "description": (
            "Semantic search across the full text of all ingested books. "
            "Use this to find passages, arguments, or ideas — not just titles. "
            "Unlike search_books_metadata which matches keywords in titles, this "
            "understands meaning: searching 'managing stress' will find passages "
            "about coping with anxiety even if those words don't appear verbatim. "
            "Returns ranked passages with the book title, author, and relevance score."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language question or phrase to search for.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of passages to return. Defaults to 5.",
                },
            },
            "required": ["query"],
        },
    },
]


# ---------------------------------------------------------------------------
# Execution functions
#
# These are called by the agent loop — not by Claude. Claude only produces a
# tool_use block naming the tool and its arguments. The loop reads that block
# and calls the matching function below.
# ---------------------------------------------------------------------------

def search_books_metadata(query: str, limit: int = 10) -> list[dict]:
    response = httpx.get(f"{BOOKSHELF_API_URL}/books", params={"q": query, "limit": limit})
    response.raise_for_status()
    return response.json()


def list_books(
    genre: str = None,
    language: str = None,
    author: str = None,
    limit: int = 20,
) -> list[dict]:
    params = {"limit": limit}
    if genre:
        params["genre"] = genre
    if language:
        params["language"] = language
    if author:
        params["author"] = author
    response = httpx.get(f"{BOOKSHELF_API_URL}/books", params=params)
    response.raise_for_status()
    return response.json()


def get_book(book_id: int) -> dict:
    response = httpx.get(f"{BOOKSHELF_API_URL}/books/{book_id}")
    response.raise_for_status()
    return response.json()


def search_book_contents(query: str, top_k: int = 5) -> list[dict]:
    response = httpx.get(
        f"{BOOKSHELF_API_URL}/search/contents",
        params={"q": query, "top_k": top_k},
    )
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Dispatcher
#
# The agent loop calls execute(name, input) for every tool_use block Claude
# returns. Adding a new tool means adding it to TOOLS above and adding one
# line here — the loop never needs to change.
# ---------------------------------------------------------------------------

def execute(tool_name: str, tool_input: dict):
    if tool_name == "search_books_metadata":
        return search_books_metadata(**tool_input)
    if tool_name == "list_books":
        return list_books(**tool_input)
    if tool_name == "get_book":
        return get_book(**tool_input)
    if tool_name == "search_book_contents":
        return search_book_contents(**tool_input)
    raise ValueError(f"Unknown tool: {tool_name!r}")
