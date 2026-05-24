"""Unit tests for tool functions (no network/LLM calls)."""
import pytest
from tools.database_tool import query_database, get_customer_profile, book_ticket
from tools.document_tool import summarize_document, generate_invoice
from tools.registry import get_all_tools, get_tool_by_name, get_tools_for_task


class TestDatabaseTools:

    @pytest.mark.asyncio
    async def test_query_database_orders(self):
        result = await query_database.ainvoke({"table": "orders"})
        assert "ORD-001" in result

    @pytest.mark.asyncio
    async def test_query_database_with_filter(self):
        result = await query_database.ainvoke(
            {"table": "orders", "filter_field": "status", "filter_value": "shipped"}
        )
        assert "shipped" in result.lower()

    @pytest.mark.asyncio
    async def test_query_database_unknown_table(self):
        result = await query_database.ainvoke({"table": "nonexistent"})
        assert "No table found" in result

    @pytest.mark.asyncio
    async def test_get_customer_profile(self):
        result = await get_customer_profile.ainvoke({"customer_id": "CUST-001"})
        assert "Alice" in result
        assert "gold" in result

    @pytest.mark.asyncio
    async def test_get_customer_profile_not_found(self):
        result = await get_customer_profile.ainvoke({"customer_id": "CUST-999"})
        assert "not found" in result.lower()

    @pytest.mark.asyncio
    async def test_book_ticket_returns_pnr(self):
        result = await book_ticket.ainvoke(
            {"flight_id": "DL401", "passenger_name": "John Doe", "seat_class": "economy"}
        )
        assert "PNR" in result
        assert "CONFIRMED" in result


class TestDocumentTools:

    @pytest.mark.asyncio
    async def test_summarize_short_text_unchanged(self):
        text = "This is short."
        result = await summarize_document.ainvoke({"content": text, "max_words": 200})
        assert result == text

    @pytest.mark.asyncio
    async def test_summarize_long_text_truncates(self):
        text = " ".join([f"word{i}" for i in range(500)])
        result = await summarize_document.ainvoke({"content": text, "max_words": 50})
        assert "truncated" in result
        assert len(result.split()) < 100

    @pytest.mark.asyncio
    async def test_generate_invoice_total(self):
        import json
        items = json.dumps([
            {"description": "Consulting", "amount": 1000.0},
            {"description": "License", "amount": 250.0},
        ])
        result = await generate_invoice.ainvoke({"client_name": "Acme Corp", "items": items})
        assert "1250.00" in result
        assert "Acme Corp" in result


class TestToolRegistry:

    def test_get_all_tools_not_empty(self):
        tools = get_all_tools()
        assert len(tools) > 0

    def test_get_tool_by_name_found(self):
        tool = get_tool_by_name("search_flights")
        assert tool is not None
        assert tool.name == "search_flights"

    def test_get_tool_by_name_not_found(self):
        assert get_tool_by_name("nonexistent_tool") is None

    def test_get_tools_for_travel_task(self):
        tools = get_tools_for_task("book a flight to London")
        names = [t.name for t in tools]
        assert "search_flights" in names
        assert "book_ticket" in names

    def test_get_tools_for_email_task(self):
        tools = get_tools_for_task("send email to client")
        names = [t.name for t in tools]
        assert "send_email" in names
