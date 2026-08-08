from __future__ import annotations

import logging
import smtplib
import ssl
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any

from app.config import Settings
from app.models import UserRecord
from app.storage.base import Storage

logger = logging.getLogger(__name__)


class EmailService:
    """Deliver account-verification and password-reset links.

    Delivery metadata is persisted before transmission so an SMTP failure is
    observable without returning a different HTTP response for an existing and
    a non-existing account. Raw one-time links are exposed only in non-production
    console mode for local testing.
    """

    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage

    def send_account_link(
        self,
        *,
        user: UserRecord,
        purpose: str,
        url: str,
    ) -> dict[str, Any]:
        product = self.settings.app_name
        if purpose == "verify_email":
            subject = f"Verify your {product} email"
            heading = "Verify your email"
            action = "Verify email"
            explanation = (
                "Confirm this address so account recovery and professional evidence "
                "sharing remain under your control."
            )
        else:
            subject = f"Reset your {product} password"
            heading = "Reset your password"
            action = "Reset password"
            explanation = (
                "Use this one-time link to choose a new password. Ignore this message "
                "if you did not request it."
            )

        text = (
            f"{heading}\n\n{explanation}\n\n{action}: {url}\n\n"
            "This link expires automatically and works only once. Never forward it "
            "or share it with anyone."
        )
        now = datetime.now(timezone.utc)
        outbox_id = str(uuid.uuid4())
        mode = self.settings.effective_email_delivery_mode
        outbox: dict[str, Any] = {
            "id": outbox_id,
            "user_id": user.id,
            "recipient": str(user.email),
            "purpose": purpose,
            "subject": subject,
            "delivery_mode": mode,
            "status": "queued",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        self.storage.save_entity("email_outbox", outbox_id, outbox)

        try:
            if mode == "smtp":
                self._send_smtp(str(user.email), subject, text)
                outbox["status"] = "sent"
            elif mode == "console":
                if self.settings.environment == "production":
                    logger.warning(
                        "Account email was not delivered because console mode is disabled for production purpose=%s recipient=%s",
                        purpose,
                        user.email,
                    )
                    outbox["status"] = "disabled"
                else:
                    logger.warning(
                        "ACCOUNT EMAIL purpose=%s recipient=%s url=%s",
                        purpose,
                        user.email,
                        url,
                    )
                    outbox["status"] = "logged"
            else:
                outbox["status"] = "disabled"
                logger.warning(
                    "Account email delivery is disabled purpose=%s recipient=%s",
                    purpose,
                    user.email,
                )
        except Exception as exc:  # SMTP/network behavior is environment-dependent.
            outbox["status"] = "failed"
            outbox["error_type"] = type(exc).__name__
            logger.exception(
                "Account email delivery failed purpose=%s recipient=%s error_type=%s",
                purpose,
                user.email,
                type(exc).__name__,
            )

        outbox["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.storage.save_entity("email_outbox", outbox_id, outbox)
        result: dict[str, Any] = {"mode": mode, "status": outbox["status"]}
        if self.settings.environment != "production" and mode == "console":
            result["debug_url"] = url
        return result

    def _send_smtp(self, recipient: str, subject: str, text: str) -> None:
        if not self.settings.smtp_host:
            raise RuntimeError("SMTP_HOST is not configured.")
        if self.settings.smtp_username and not self.settings.smtp_password:
            raise RuntimeError("SMTP_PASSWORD is required when SMTP_USERNAME is configured.")

        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.settings.email_from
        message["To"] = recipient
        message.set_content(text)

        _, envelope_from = parseaddr(self.settings.email_from)
        envelope_from = envelope_from or self.settings.smtp_username or "no-reply@example.com"
        with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=20) as client:
            client.ehlo()
            if self.settings.smtp_starttls:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if self.settings.smtp_username:
                client.login(self.settings.smtp_username, self.settings.smtp_password or "")
            client.send_message(message, from_addr=envelope_from, to_addrs=[recipient])
