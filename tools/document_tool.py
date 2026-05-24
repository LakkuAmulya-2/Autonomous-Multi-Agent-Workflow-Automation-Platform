"""Document generation tools — PDF reports, invoices, and LLM-powered summarisation.

PDF backend: ReportLab (reportlab>=4.0) — install with pip install reportlab.
If reportlab isn't installed, the tool falls back to plain-text output and
logs a warning. Enough to keep workflows running; install reportlab for prod.

Why ReportLab over WeasyPrint?
  WeasyPrint requires a native GTK stack which is painful in Docker slim images.
  ReportLab is pure Python, installs anywhere, and handles the formatting we need.
  WeasyPrint is better for pixel-perfect HTML-to-PDF; we don't need that.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import structlog
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from configs.settings import get_settings

logger = structlog.get_logger(__name__)

_OUTPUT_DIR = Path(os.getenv("REPORTS_DIR", "/tmp/agent_reports"))  # noqa: S108


def _ensure_output_dir() -> Path:
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return _OUTPUT_DIR


def _build_pdf(title: str, sections: list[dict]) -> Path:
    """Generate a PDF using ReportLab. Raises ImportError if not installed."""
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
    from reportlab.lib import colors

    out_dir = _ensure_output_dir()
    filename = f"{title.lower().replace(' ', '_')}_{uuid.uuid4().hex[:6]}.pdf"
    filepath = out_dir / filename

    doc = SimpleDocTemplate(str(filepath), pagesize=letter,
                            rightMargin=inch, leftMargin=inch,
                            topMargin=inch, bottomMargin=inch)
    styles = getSampleStyleSheet()
    heading_style = ParagraphStyle(
        "Heading", parent=styles["Heading2"],
        textColor=colors.HexColor("#1a1a2e"), spaceAfter=6,
    )
    body_style = styles["BodyText"]
    body_style.spaceAfter = 4

    story = [
        Paragraph(title, styles["Title"]),
        Spacer(1, 0.2 * inch),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cccccc")),
        Spacer(1, 0.2 * inch),
    ]

    for section in sections:
        heading = section.get("heading", "")
        content = section.get("content", "")
        if heading:
            story.append(Paragraph(heading, heading_style))
        if content:
            # Split on newlines so multi-line content renders properly
            for line in content.split("\n"):
                if line.strip():
                    story.append(Paragraph(line.strip(), body_style))
            story.append(Spacer(1, 0.1 * inch))

    doc.build(story)
    return filepath


@tool
async def generate_pdf_report(title: str, sections: str) -> str:
    """Generate a PDF report from structured content.

    Args:
        title: Report title displayed on the first page.
        sections: JSON string of [{'heading': str, 'content': str}] dicts.

    Returns:
        File path to the generated PDF (or plain-text path if reportlab unavailable).
    """
    logger.info("tool.generate_pdf_report", title=title)

    try:
        parsed = json.loads(sections)
        if not isinstance(parsed, list):
            parsed = [{"heading": "Report", "content": sections}]
    except json.JSONDecodeError:
        parsed = [{"heading": "Report", "content": sections}]

    try:
        filepath = _build_pdf(title, parsed)
        logger.info("tool.generate_pdf_report.success", path=str(filepath))
        return f"PDF generated: {filepath} | {len(parsed)} sections | Title: {title}"
    except ImportError:
        # ReportLab not installed — write plain text as fallback
        logger.warning("tool.generate_pdf_report.no_reportlab")
        out_dir = _ensure_output_dir()
        txt_path = out_dir / f"{title.lower().replace(' ', '_')}.txt"
        with open(txt_path, "w") as f:
            f.write(f"# {title}\n\n")
            for sec in parsed:
                f.write(f"## {sec.get('heading', '')}\n{sec.get('content', '')}\n\n")
        return (
            f"[ReportLab not installed — saved as plain text: {txt_path}]\n"
            f"Install with: pip install reportlab"
        )


@tool
async def generate_invoice(client_name: str, items: str, currency: str = "USD") -> str:
    """Generate a billing invoice from line items.

    Args:
        client_name: Name of the client or company.
        items: JSON list of {{'description': str, 'quantity': int, 'unit_price': float}}.
        currency: ISO 4217 currency code (default USD).

    Returns:
        Formatted invoice text with itemised breakdown and total.
    """
    logger.info("tool.generate_invoice", client=client_name, currency=currency)

    try:
        parsed_items = json.loads(items)
    except json.JSONDecodeError:
        return f"Invalid items format. Expected JSON array, got: {items[:100]}"

    invoice_num = f"INV-{uuid.uuid4().hex[:8].upper()}"
    from datetime import date
    today = date.today().isoformat()

    lines = [
        f"{'═' * 52}",
        f"  INVOICE {invoice_num}",
        f"  Date: {today}",
        f"{'═' * 52}",
        f"  Bill To: {client_name}",
        f"{'─' * 52}",
        f"  {'Item':<28} {'Qty':>4} {'Unit':>8} {'Amount':>8}",
        f"{'─' * 52}",
    ]

    subtotal = 0.0
    for item in parsed_items:
        desc = item.get("description", "Service")[:27]
        qty = int(item.get("quantity", 1))
        unit = float(item.get("unit_price", item.get("amount", 0)))
        amount = qty * unit
        subtotal += amount
        lines.append(f"  {desc:<28} {qty:>4} {unit:>8.2f} {amount:>8.2f}")

    tax_rate = 0.10  # 10% — make configurable if needed
    tax = subtotal * tax_rate
    total = subtotal + tax

    lines += [
        f"{'─' * 52}",
        f"  {'Subtotal':<40} {currency} {subtotal:>8.2f}",
        f"  {'Tax (10%)':<40} {currency} {tax:>8.2f}",
        f"{'═' * 52}",
        f"  {'TOTAL DUE':<40} {currency} {total:>8.2f}",
        f"{'═' * 52}",
        f"  Payment due within 30 days. Thank you.",
    ]

    return "\n".join(lines)


@tool
async def summarize_document(content: str, max_words: int = 200) -> str:
    """Summarise a long document using LLM — not naive truncation.

    Args:
        content: Full document text (any length).
        max_words: Target summary length in words.

    Returns:
        Coherent summary preserving key facts and conclusions.
    """
    word_count = len(content.split())
    logger.info("tool.summarize_document", input_words=word_count, target=max_words)

    if word_count <= max_words:
        return content  # already short enough, no need to call LLM

    settings = get_settings()
    llm = ChatOpenAI(
        model=settings.model_simple,
        api_key=settings.openai_api_key,
        temperature=0.1,  # low temperature for faithful summarisation
    )

    # For very long documents we need to chunk before summarising.
    # Simple heuristic: if content > ~12k words, split it in half and summarise each,
    # then summarise the summaries. Not the fanciest approach but reliable.
    # TODO: replace with LangChain's map-reduce summarisation chain for docs > 50k words
    if word_count > 12_000:
        words = content.split()
        mid = len(words) // 2
        half1 = " ".join(words[:mid])
        half2 = " ".join(words[mid:])

        r1 = await llm.ainvoke(f"Summarise this in {max_words // 2} words:\n\n{half1}")
        r2 = await llm.ainvoke(f"Summarise this in {max_words // 2} words:\n\n{half2}")
        combined = f"{r1.content}\n\n{r2.content}"

        final = await llm.ainvoke(
            f"Combine and summarise these two summaries in {max_words} words, "
            f"preserving all key facts:\n\n{combined}"
        )
        return final.content if hasattr(final, "content") else str(final)

    response = await llm.ainvoke(
        f"Summarise the following document in approximately {max_words} words. "
        f"Preserve all key facts, figures, and conclusions. "
        f"Do not add information not present in the document.\n\n"
        f"Document:\n{content}"
    )
    summary = response.content if hasattr(response, "content") else str(response)
    logger.info("tool.summarize_document.done", output_words=len(summary.split()))
    return summary
