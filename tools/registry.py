"""Central tool registry — all agent-callable tools in one place."""
from __future__ import annotations

from langchain_core.tools import BaseTool

from tools.search import search_web, search_flights, search_hotels
from tools.email_tool import send_email, draft_email
from tools.document_tool import generate_pdf_report, generate_invoice, summarize_document
from tools.database_tool import query_database, get_customer_profile, book_ticket

_ALL_TOOLS: list[BaseTool] = [
    search_web,
    search_flights,
    search_hotels,
    send_email,
    draft_email,
    generate_pdf_report,
    generate_invoice,
    summarize_document,
    query_database,
    get_customer_profile,
    book_ticket,
]

_TOOL_MAP: dict[str, BaseTool] = {t.name: t for t in _ALL_TOOLS}


def get_all_tools() -> list[BaseTool]:
    return _ALL_TOOLS


def get_tool_by_name(name: str) -> BaseTool | None:
    return _TOOL_MAP.get(name)


def get_tools_for_task(task_description: str) -> list[BaseTool]:
    """Heuristically select relevant tools for a given task description."""
    desc = task_description.lower()
    selected = []

    if any(kw in desc for kw in ["flight", "travel", "book", "ticket"]):
        selected += [search_flights, book_ticket, search_hotels]
    if any(kw in desc for kw in ["email", "message", "notify", "send"]):
        selected += [send_email, draft_email]
    if any(kw in desc for kw in ["report", "pdf", "document", "invoice"]):
        selected += [generate_pdf_report, generate_invoice, summarize_document]
    if any(kw in desc for kw in ["database", "order", "customer", "inventory", "query"]):
        selected += [query_database, get_customer_profile]
    if any(kw in desc for kw in ["search", "find", "lookup", "research"]):
        selected += [search_web]

    # De-duplicate while preserving order
    seen = set()
    result = []
    for t in selected:
        if t.name not in seen:
            seen.add(t.name)
            result.append(t)

    return result or _ALL_TOOLS
