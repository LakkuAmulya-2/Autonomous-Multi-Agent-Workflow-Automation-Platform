"""Seed the vector store with sample enterprise knowledge documents.

Usage:
    python retrieval/seed.py
"""
import asyncio
from retrieval.retriever import ingest_documents

SAMPLE_DOCUMENTS = [
    {
        "id": "policy-travel-001",
        "text": (
            "Corporate Travel Policy: All business travel must be booked at least "
            "7 days in advance. Economy class is required for flights under 6 hours. "
            "Business class may be approved for flights over 6 hours with manager sign-off. "
            "Hotel stays must not exceed $250/night without CFO approval. "
            "All receipts must be submitted within 30 days of travel."
        ),
        "metadata": {"category": "policy", "department": "finance"},
    },
    {
        "id": "policy-expense-001",
        "text": (
            "Expense Reimbursement Policy: Employees can claim up to $50/day for meals. "
            "Client entertainment requires prior approval and cannot exceed $200 per person. "
            "All claims must include itemized receipts. Reimbursement is processed bi-weekly. "
            "International travel expenses must be converted using the official exchange rate "
            "on the date of expenditure."
        ),
        "metadata": {"category": "policy", "department": "finance"},
    },
    {
        "id": "process-onboarding-001",
        "text": (
            "Employee Onboarding Process: New employees must complete HR orientation on Day 1. "
            "IT equipment requests must be submitted 3 days before start date. "
            "Access to production systems requires security training completion. "
            "All employees must sign the NDA and code of conduct within first week. "
            "The buddy system pairs each new hire with a senior team member for 30 days."
        ),
        "metadata": {"category": "process", "department": "hr"},
    },
    {
        "id": "product-widget-pro-001",
        "text": (
            "Widget Pro Specifications: The Widget Pro (SKU-A) is our flagship product. "
            "Dimensions: 15cm x 10cm x 5cm. Weight: 450g. "
            "Compatible with all standard interfaces. Operating temperature: -20°C to 85°C. "
            "Warranty: 2 years. Minimum order quantity: 10 units. "
            "Available in black, silver, and custom colors with MOQ 500."
        ),
        "metadata": {"category": "product", "sku": "SKU-A"},
    },
    {
        "id": "sla-support-001",
        "text": (
            "Customer Support SLA: Priority 1 (system down) incidents must be acknowledged "
            "within 15 minutes and resolved within 4 hours. "
            "Priority 2 (major feature broken) must be acknowledged within 1 hour and "
            "resolved within 24 hours. Priority 3 (minor issues) have a 72-hour resolution target. "
            "All customers on Enterprise tier receive 24/7 phone support. "
            "Standard tier customers receive business-hours email support only."
        ),
        "metadata": {"category": "sla", "department": "support"},
    },
]


async def main() -> None:
    count = await ingest_documents(SAMPLE_DOCUMENTS)
    print(f"Seeded {count} chunks from {len(SAMPLE_DOCUMENTS)} documents.")


if __name__ == "__main__":
    asyncio.run(main())
