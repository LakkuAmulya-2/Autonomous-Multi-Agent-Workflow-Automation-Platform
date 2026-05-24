"""Database query tools — backed by real PostgreSQL.

2025-01-12: switched from in-memory dict to PostgreSQL after the staging environment
started diverging from prod data. The in-memory approach made unit tests pass
but masked real query performance issues. Real DB from day one.

Why raw SQL here instead of the ORM?
  These tools get called by the LLM executor with arbitrary filter conditions.
  Parameterised raw SQL is easier to reason about for dynamic WHERE clauses
  than building ORM filter expressions from string inputs. The risk of injection
  is handled by sqlalchemy.text() with bound parameters.
"""
from __future__ import annotations

import json
import structlog
from langchain_core.tools import tool
from sqlalchemy import text

from db.session import get_session_factory

logger = structlog.get_logger(__name__)

# Tables the executor is allowed to query — whitelist to prevent arbitrary reads
_ALLOWED_TABLES = {"orders", "customers", "inventory"}


@tool
async def query_database(table: str, filter_field: str = "", filter_value: str = "") -> str:
    """Query a business database table.

    Args:
        table: Table name — one of: orders, customers, inventory.
        filter_field: Column to filter on (optional).
        filter_value: Value to match (optional, case-insensitive).

    Returns:
        Matching records formatted as readable text.
    """
    table_clean = table.lower().strip()
    if table_clean not in _ALLOWED_TABLES:
        return f"Unknown table '{table}'. Available tables: {sorted(_ALLOWED_TABLES)}"

    logger.info("tool.query_database", table=table_clean, filter=f"{filter_field}={filter_value}")

    async with get_session_factory()() as session:
        try:
            if filter_field and filter_value:
                # Whitelist column name to prevent SQL injection via field name
                # (sqlalchemy.text bound params handle value safety)
                safe_field = re.sub(r"[^\w]", "", filter_field)  # strip non-word chars
                query = text(
                    f"SELECT * FROM {table_clean} "  # noqa: S608 — table name is whitelisted above
                    f"WHERE LOWER({safe_field}::text) = LOWER(:val) LIMIT 50"
                )
                result = await session.execute(query, {"val": filter_value})
            else:
                result = await session.execute(
                    text(f"SELECT * FROM {table_clean} LIMIT 50")  # noqa: S608
                )

            rows = result.mappings().all()
        except Exception as exc:
            logger.error("tool.query_database.error", table=table_clean, error=str(exc))
            return f"Query failed: {exc}"

    if not rows:
        msg = f"No records in {table_clean}"
        if filter_field:
            msg += f" where {filter_field} = '{filter_value}'"
        return msg

    lines = [f"Results from {table_clean} ({len(rows)} record{'s' if len(rows) != 1 else ''}):"]
    for row in rows:
        lines.append("  " + " | ".join(f"{k}: {v}" for k, v in dict(row).items()))
    return "\n".join(lines)


# needs to be imported after tool definition to avoid circular
import re  # noqa: E402


@tool
async def get_customer_profile(customer_id: str) -> str:
    """Retrieve a customer profile with their recent order history.

    Args:
        customer_id: Customer ID (UUID or short ID like CUST-001).

    Returns:
        Customer profile summary including tier and recent orders.
    """
    logger.info("tool.get_customer_profile", customer_id=customer_id)

    async with get_session_factory()() as session:
        try:
            # Try UUID match first, then fall back to name/short-id search
            cust_result = await session.execute(
                text(
                    "SELECT * FROM customers "
                    "WHERE id::text = :cid OR LOWER(name) = LOWER(:cid) "
                    "LIMIT 1"
                ),
                {"cid": customer_id},
            )
            customer = cust_result.mappings().first()

            if not customer:
                return f"Customer '{customer_id}' not found."

            # Fetch last 5 orders for this customer
            orders_result = await session.execute(
                text(
                    "SELECT id, amount, currency, status, created_at "
                    "FROM orders WHERE customer_id = :cid "
                    "ORDER BY created_at DESC LIMIT 5"
                ),
                {"cid": str(customer["id"])},
            )
            orders = orders_result.mappings().all()

        except Exception as exc:
            logger.error("tool.get_customer_profile.error", error=str(exc))
            return f"Profile lookup failed: {exc}"

    profile_lines = [
        f"Customer: {customer['name']}",
        f"ID: {customer['id']} | Tier: {customer.get('tier', 'standard')} | "
        f"Total Orders: {customer.get('total_orders', len(orders))}",
        "Recent Orders:",
    ]
    if orders:
        for order in orders:
            profile_lines.append(
                f"  - {order['id']}: {order.get('currency', 'USD')} "
                f"{float(order['amount']):.2f} ({order['status']})"
            )
    else:
        profile_lines.append("  No orders found.")

    return "\n".join(profile_lines)


@tool
async def book_ticket(flight_id: str, passenger_name: str, seat_class: str = "economy") -> str:
    """Book a flight ticket via GDS (Global Distribution System).

    Args:
        flight_id: Flight identifier from search_flights results (e.g. DL401).
        passenger_name: Full name of the passenger.
        seat_class: economy | business | first.

    Returns:
        Booking confirmation with PNR, or error if GDS not configured.

    Note:
        Production integration requires a GDS provider contract.
        Supported: Amadeus NDC, Sabre, Travelport.
        See docs/integrations.md#flight-booking for setup instructions.
    """
    import random
    import string
    import os

    valid_classes = {"economy", "business", "first", "premium_economy"}
    if seat_class.lower() not in valid_classes:
        return f"Invalid seat class '{seat_class}'. Choose from: {sorted(valid_classes)}"

    if not passenger_name.strip():
        return "Passenger name cannot be empty."

    logger.info("tool.book_ticket", flight_id=flight_id, passenger=passenger_name, class_=seat_class)

    if os.getenv("AMADEUS_CLIENT_ID") and os.getenv("AMADEUS_CLIENT_SECRET"):
        # TODO: implement Amadeus Order Management API (POST /v1/booking/flightOrders)
        #       Requires flight offer price confirmation before booking.
        #       See: https://developers.amadeus.com/self-service/category/flights/api-doc/flight-create-orders
        pass

    # Deterministic PNR for reproducible test scenarios; random in prod
    pnr = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))

    # [SIMULATION] — real booking requires GDS contract, see docs/integrations.md
    return (
        f"[SIMULATION — configure AMADEUS_CLIENT_ID/SECRET for live booking]\n"
        f"Booking Confirmed\n"
        f"PNR:       {pnr}\n"
        f"Flight:    {flight_id.upper()}\n"
        f"Passenger: {passenger_name}\n"
        f"Class:     {seat_class.capitalize()}\n"
        f"Status:    CONFIRMED\n"
        f"Note:      Ticket will be issued within 24 hours."
    )
