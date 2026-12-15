from __future__ import annotations

import smtplib
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from .config import Settings
from .utils import utc_now

LOGO_PATH = Path(__file__).resolve().parent / "static" / "neuralnotes-logo.png"


class EmailDeliveryError(RuntimeError):
    pass


@dataclass
class DeliveryResult:
    status: str
    recipient: str
    artifact_path: str | None = None


class Emailer:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def mode(self) -> str:
        if self.settings.email_mode == "dry_run":
            return "dry_run"
        if self.settings.email_mode == "smtp":
            return "smtp"
        return "smtp" if self.settings.smtp_host else "dry_run"

    def send(
        self,
        *,
        subject: str,
        html: str,
        text: str,
        token: str,
        recipient: str | None = None,
    ) -> DeliveryResult:
        recipient = recipient or self.settings.email_to or "inbox@localhost"
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.settings.email_from
        message["To"] = recipient
        message["Date"] = datetime.now(timezone.utc).astimezone().strftime("%a, %d %b %Y %H:%M:%S %z")
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        if LOGO_PATH.exists() and "cid:neuralnotes-logo" in html:
            payload = message.get_payload()
            if isinstance(payload, list) and len(payload) >= 2:
                payload[1].add_related(
                    LOGO_PATH.read_bytes(),
                    maintype="image",
                    subtype="png",
                    cid="<neuralnotes-logo>",
                    filename="neuralnotes-logo.png",
                )

        if self.mode == "dry_run":
            outbox = self.settings.outbox_dir
            outbox.mkdir(parents=True, exist_ok=True)
            stamp = utc_now().strftime("%Y%m%dT%H%M%SZ")
            path = outbox / f"{stamp}_{token}.eml"
            path.write_bytes(message.as_bytes())
            return DeliveryResult(status="dry_run", recipient=recipient, artifact_path=str(path))

        if not self.settings.email_to:
            raise EmailDeliveryError("EMAIL_TO is required when sending through SMTP")
        if not self.settings.smtp_host:
            raise EmailDeliveryError("SMTP_HOST is required when sending through SMTP")
        try:
            if self.settings.smtp_ssl:
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    self.settings.smtp_host, self.settings.smtp_port, timeout=30
                )
            else:
                server = smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=30)
            with server:
                if self.settings.smtp_starttls and not self.settings.smtp_ssl:
                    server.starttls()
                if self.settings.smtp_username:
                    server.login(self.settings.smtp_username, self.settings.smtp_password)
                server.send_message(message)
        except Exception as exc:  # noqa: BLE001 - normalize SMTP failures
            raise EmailDeliveryError(f"SMTP delivery failed: {exc}") from exc
        return DeliveryResult(status="sent", recipient=recipient)
