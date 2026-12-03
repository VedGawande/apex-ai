"""Lead automation workflow: email notifications and step-by-step audit logging."""

from email.message import EmailMessage
import logging
import smtplib
from typing import Any

from app.config import Settings
from app.database import log_automation_step

logger = logging.getLogger(__name__)


def _send_smtp_email(
    settings: Settings,
    *,
    to_email: str,
    subject: str,
    body: str,
) -> None:
    """Send a plain-text email via SMTP using STARTTLS or SSL."""
    msg = EmailMessage()
    msg["From"] = settings.smtp_user
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def _run_email_step(
    *,
    settings: Settings,
    lead_id: int,
    step_name: str,
    to_email: str,
    subject: str,
    body: str,
) -> None:
    """Execute one email step safely and record success, skipped, or failed."""
    if not settings.is_smtp_configured:
        log_automation_step(
            settings.database_path,
            lead_id=lead_id,
            step=step_name,
            status="skipped",
            detail="SMTP not configured; email step skipped.",
        )
        return

    try:
        _send_smtp_email(
            settings,
            to_email=to_email,
            subject=subject,
            body=body,
        )
        log_automation_step(
            settings.database_path,
            lead_id=lead_id,
            step=step_name,
            status="success",
            detail=f"Email sent to {to_email}.",
        )
    except Exception as exc:
        logger.exception("Automation step %s failed for lead %s", step_name, lead_id)
        log_automation_step(
            settings.database_path,
            lead_id=lead_id,
            step=step_name,
            status="failed",
            detail=f"SMTP error: {exc}",
        )


def run_lead_automation(lead: dict[str, Any], settings: Settings) -> None:
    """Run background email automation steps for a newly captured lead."""
    lead_id = int(lead["id"])

    admin_subject = f"[{settings.business_name}] New Lead: {lead['name']} ({lead['interest']})"
    admin_body = (
        f"A new lead was submitted on {settings.business_name}.\n\n"
        f"Lead ID: {lead_id}\n"
        f"Name: {lead['name']}\n"
        f"Email: {lead['email']}\n"
        f"Phone: {lead['phone']}\n"
        f"Program Interest: {lead['interest']}\n"
        f"Message: {lead.get('message') or '(none)'}\n"
        f"Submitted At (UTC): {lead['created_at']}\n"
    )
    _run_email_step(
        settings=settings,
        lead_id=lead_id,
        step_name="notify_admin",
        to_email=settings.admin_email,
        subject=admin_subject,
        body=admin_body,
    )

    lead_subject = f"Thank you for contacting {settings.business_name}"
    lead_body = (
        f"Hi {lead['name']},\n\n"
        f"Thank you for your inquiry regarding \"{lead['interest']}\" at {settings.business_name}.\n"
        "We have received your details and an advisor will contact you within one business day.\n\n"
        "Summary of your inquiry:\n"
        f"- Phone: {lead['phone']}\n"
        f"- Message: {lead.get('message') or 'No additional message provided.'}\n\n"
        f"Best regards,\n{settings.business_name} Admissions Team\n"
    )
    _run_email_step(
        settings=settings,
        lead_id=lead_id,
        step_name="send_confirmation",
        to_email=lead["email"],
        subject=lead_subject,
        body=lead_body,
    )
