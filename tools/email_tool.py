"""Email tools — send via SendGrid, draft via LLM.

Why SendGrid over plain SMTP?
  SMTP from cloud VMs (AWS/GCP/Azure) is blocked by default to prevent spam abuse.
  SendGrid works out of the box from any provider and gives delivery analytics.
  If SENDGRID_API_KEY is not set, we log the email and return a dev-mode confirmation
  so the rest of the workflow doesn't break during local development.

Setup: https://app.sendgrid.com → Settings → API Keys → Create (Mail Send permission)
"""
from __future__ import annotations

import os
import structlog
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from configs.settings import get_settings

logger = structlog.get_logger(__name__)

# Sender identity — override via env in production
_FROM_EMAIL = os.getenv("SENDGRID_FROM_EMAIL", "platform@agentworkflow.ai")
_FROM_NAME = os.getenv("SENDGRID_FROM_NAME", "Agent Workflow Platform")


async def _send_via_sendgrid(to: str, subject: str, body: str) -> dict:
    """Send a plain-text email through SendGrid's v3 Mail Send API."""
    import httpx
    api_key = os.getenv("SENDGRID_API_KEY", "")
    payload = {
        "personalizations": [{"to": [{"email": to}]}],
        "from": {"email": _FROM_EMAIL, "name": _FROM_NAME},
        "subject": subject,
        "content": [{"type": "text/plain", "value": body}],
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
    # SendGrid returns 202 Accepted with empty body on success
    return {"status": "delivered", "to": to, "subject": subject}


@tool
async def send_email(to: str, subject: str, body: str) -> str:
    """Send an email to a recipient.

    Args:
        to: Recipient email address.
        subject: Email subject line.
        body: Email body (plain text).

    Returns:
        Delivery confirmation or dev-mode notice.
    """
    logger.info("tool.send_email", to=to, subject=subject, body_len=len(body))

    if os.getenv("SENDGRID_API_KEY"):
        try:
            result = await _send_via_sendgrid(to, subject, body)
            return f"Email delivered | To: {result['to']} | Subject: '{result['subject']}'"
        except Exception as exc:
            logger.error("tool.send_email.sendgrid_error", to=to, error=str(exc))
            return f"Email delivery failed: {exc}. Check SENDGRID_API_KEY and sender verification."

    # Dev mode — log and confirm without actually sending
    # FIXME: add a dev SMTP fallback (MailHog/Mailtrap) for local integration testing
    logger.info("tool.send_email.dev_mode", to=to, subject=subject)
    return (
        f"[DEV MODE — email not sent. Set SENDGRID_API_KEY to enable delivery]\n"
        f"Would have sent:\n"
        f"  To:      {to}\n"
        f"  Subject: {subject}\n"
        f"  Length:  {len(body)} characters"
    )


@tool
async def draft_email(to: str, context: str) -> str:
    """Generate a professional email draft based on context using LLM.

    Args:
        to: Recipient name or email address.
        context: Description of what the email should convey.

    Returns:
        A complete email draft with Subject and Body.
    """
    logger.info("tool.draft_email", to=to, context=context[:80])
    settings = get_settings()

    llm = ChatOpenAI(
        model=settings.model_simple,
        api_key=settings.openai_api_key,
        temperature=0.4,  # slight creativity for natural-sounding emails
    )

    prompt = (
        f"Write a concise, professional business email.\n\n"
        f"Recipient: {to}\n"
        f"Purpose: {context}\n\n"
        f"Format your response exactly as:\n"
        f"Subject: <subject line>\n\n"
        f"<email body>\n\n"
        f"Keep it under 150 words. Use a professional but warm tone."
    )

    response = await llm.ainvoke(prompt)
    draft = response.content if hasattr(response, "content") else str(response)

    logger.info("tool.draft_email.completed", draft_len=len(draft))
    return draft
