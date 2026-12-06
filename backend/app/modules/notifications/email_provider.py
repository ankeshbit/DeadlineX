"""Reusable EmailProvider abstraction supporting Mailpit/SMTP, Resend, and Console backends."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from uuid import uuid4

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailSendResult:
    """Outcome of a single email provider delivery attempt."""

    delivered: bool
    provider_message_id: str | None = None
    error: str | None = None
    retryable: bool = True


class EmailProvider(Protocol):
    """Protocol implemented by pluggable outbound email transports."""

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> EmailSendResult:
        """Deliver one transactional email or return a sanitized failure outcome."""
        ...


class ConsoleEmailProvider:
    """Development/test provider that logs delivery events without external network calls."""

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> EmailSendResult:
        logger.info(
            "Console email delivery",
            extra={
                "provider": "console",
                "idempotency_key": idempotency_key,
                "subject": subject[:120],
            },
        )
        return EmailSendResult(
            delivered=True,
            provider_message_id=f"console-{idempotency_key[:20]}",
        )


class SmtpEmailProvider:
    """Standard SMTP provider compatible with Mailpit local development and SMTP relays."""

    def __init__(self, *, host: str, port: int, from_email: str, timeout: float = 10.0) -> None:
        self.host = host
        self.port = port
        self.from_email = from_email
        self.timeout = timeout

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> EmailSendResult:
        msg = EmailMessage()
        msg["From"] = self.from_email
        msg["To"] = to_email
        msg["Subject"] = subject
        message_id = f"<{uuid4()}@{self.from_email.split('@')[-1]}>"
        msg["Message-ID"] = message_id
        msg["X-DeadlineX-Idempotency-Key"] = idempotency_key
        msg.set_content(body_text)

        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as server:
                server.send_message(msg)
            return EmailSendResult(delivered=True, provider_message_id=message_id)
        except smtplib.SMTPRecipientsRefused as exc:
            return EmailSendResult(
                delivered=False,
                error=f"Recipient refused by SMTP server: {type(exc).__name__}",
                retryable=False,
            )
        except Exception as exc:
            return EmailSendResult(
                delivered=False,
                error=f"SMTP transient failure: {type(exc).__name__}",
                retryable=True,
            )


class ResendEmailProvider:
    """Resend HTTPS API provider supporting provider-level Idempotency-Key headers."""

    def __init__(self, *, api_key: str, from_email: str, timeout: float = 10.0) -> None:
        self.api_key = api_key
        self.from_email = from_email
        self.timeout = timeout

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> EmailSendResult:
        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Idempotency-Key": idempotency_key,
                    "Content-Type": "application/json",
                },
                json={
                    "from": self.from_email,
                    "to": [to_email],
                    "subject": subject,
                    "text": body_text,
                },
                timeout=self.timeout,
            )
            if 200 <= response.status_code < 300:
                payload = response.json()
                return EmailSendResult(
                    delivered=True,
                    provider_message_id=str(payload.get("id") or ""),
                )
            retryable = response.status_code == 429 or response.status_code >= 500
            return EmailSendResult(
                delivered=False,
                error=f"Email provider returned HTTP {response.status_code}",
                retryable=retryable,
            )
        except httpx.TimeoutException:
            return EmailSendResult(
                delivered=False,
                error="Email provider request timed out",
                retryable=True,
            )
        except httpx.HTTPError as exc:
            return EmailSendResult(
                delivered=False,
                error=f"Email provider transport error: {type(exc).__name__}",
                retryable=True,
            )


def get_email_provider(settings: Settings) -> EmailProvider:
    """Instantiate the configured EmailProvider without leaking secrets."""
    if settings.email_provider == "resend":
        if not settings.resend_api_key:
            if settings.app_env in ("staging", "production"):
                raise RuntimeError(
                    "RESEND_API_KEY must be configured when EMAIL_PROVIDER=resend in staging/prod"
                )
            logger.warning("RESEND_API_KEY missing; falling back to console email provider")
            return ConsoleEmailProvider()
        return ResendEmailProvider(
            api_key=settings.resend_api_key,
            from_email=settings.email_from,
        )
    if settings.email_provider == "smtp":
        return SmtpEmailProvider(
            host=settings.smtp_host,
            port=settings.smtp_port,
            from_email=settings.email_from,
        )
    return ConsoleEmailProvider()
