"""Seed the database with realistic sample data for local development.

Usage:
    python scripts/seed_db.py

Requires POSTGRES_URL in environment (or .env file loaded externally).

2025-04-05: Added this after the team kept manually inserting rows via psql
to test the database tools. Gets tedious fast. Seed is idempotent — running it
twice won't duplicate rows (checks for existing email/sku before inserting).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Make sure imports resolve from project root
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

POSTGRES_URL = os.getenv("POSTGRES_URL", "postgresql+asyncpg://localhost/agentdb")


async def seed() -> None:
    engine = create_async_engine(POSTGRES_URL, echo=False)
    SessionFactory = async_sessionmaker(engine, expire_on_commit=False)

    async with SessionFactory() as session:
        # ── Customers ────────────────────────────────────────────────────────
        customers = [
            ("Acme Corp", "billing@acme.example", "enterprise", 47),
            ("Globex Industries", "ap@globex.example", "enterprise", 23),
            ("Initech Solutions", "finance@initech.example", "standard", 8),
            ("Umbrella Ltd", "accounts@umbrella.example", "premium", 112),
            ("Stark Enterprises", "tony@stark.example", "enterprise", 200),
        ]

        customer_ids: dict[str, str] = {}
        for name, email, tier, total_orders in customers:
            existing = await session.execute(
                text("SELECT id FROM customers WHERE email = :email"),
                {"email": email},
            )
            row = existing.first()
            if row:
                customer_ids[name] = str(row[0])
                print(f"  skip customer (exists): {name}")
                continue

            result = await session.execute(
                text(
                    "INSERT INTO customers (name, email, tier, total_orders) "
                    "VALUES (:name, :email, :tier, :total) RETURNING id"
                ),
                {"name": name, "email": email, "tier": tier, "total": total_orders},
            )
            customer_ids[name] = str(result.scalar())
            print(f"  inserted customer: {name}")

        await session.commit()

        # ── Orders ───────────────────────────────────────────────────────────
        orders = [
            ("Acme Corp",          12500.00, "USD", "completed",  "Annual SaaS subscription"),
            ("Acme Corp",           3200.00, "USD", "pending",    "Professional services Q2"),
            ("Globex Industries",   8750.50, "USD", "completed",  "Hardware procurement"),
            ("Globex Industries",  15000.00, "USD", "processing", "Enterprise license renewal"),
            ("Initech Solutions",   1200.00, "USD", "completed",  "Support package"),
            ("Umbrella Ltd",       45000.00, "USD", "completed",  "Platform implementation"),
            ("Umbrella Ltd",        9800.00, "GBP", "pending",    "Consulting retainer"),
            ("Stark Enterprises", 250000.00, "USD", "completed",  "Full platform + custom dev"),
        ]

        for customer_name, amount, currency, status, description in orders:
            cid = customer_ids.get(customer_name)
            if not cid:
                continue
            await session.execute(
                text(
                    "INSERT INTO orders (customer_id, amount, currency, status, description) "
                    "VALUES (:cid::uuid, :amount, :currency, :status, :description)"
                ),
                {
                    "cid": cid, "amount": amount, "currency": currency,
                    "status": status, "description": description,
                },
            )
            print(f"  inserted order: {customer_name} / {currency} {amount}")

        await session.commit()

        # ── Inventory ────────────────────────────────────────────────────────
        inventory = [
            ("PLATFORM-CORE",   "Platform Core License",       50, 9999.00, "software"),
            ("PLATFORM-ENT",    "Platform Enterprise License",  20, 24999.00, "software"),
            ("API-ADDON",       "API Access Add-on",           200, 499.00, "software"),
            ("SUPPORT-STD",     "Standard Support Package",    150, 299.00, "services"),
            ("SUPPORT-ENT",     "Enterprise Support Package",   75, 999.00, "services"),
            ("CONSULT-DAY",     "Consulting Day Rate",         500, 1800.00, "services"),
            ("HW-SERVER-1U",    "1U Rack Server (baseline)",   30, 3200.00, "hardware"),
            ("HW-STORAGE-4TB",  "4TB NAS Storage Unit",        45, 1100.00, "hardware"),
        ]

        for sku, name, qty, price, category in inventory:
            existing = await session.execute(
                text("SELECT id FROM inventory WHERE sku = :sku"), {"sku": sku}
            )
            if existing.first():
                print(f"  skip inventory (exists): {sku}")
                continue
            await session.execute(
                text(
                    "INSERT INTO inventory (sku, name, quantity, unit_price, category) "
                    "VALUES (:sku, :name, :qty, :price, :cat)"
                ),
                {"sku": sku, "name": name, "qty": qty, "price": price, "cat": category},
            )
            print(f"  inserted inventory: {sku}")

        await session.commit()

    await engine.dispose()
    print("\nSeed complete.")


if __name__ == "__main__":
    asyncio.run(seed())
