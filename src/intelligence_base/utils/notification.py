# # Copyright (C) KonaAI - All Rights Reserved
"""This module contains the email notification class"""
import base64
import pathlib
import re
import smtplib
import time
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any
from typing import Dict
from typing import List
from typing import Optional

import pandas as pd
import validators

from intelligence_base.utils.conf import Setup
from intelligence_base.utils.global_config import GlobalSettings
from intelligence_base.utils.instance import Instance
from intelligence_base.utils.status import Status


class EmailNotification:
    """
    EmailNotification is a utility class for sending email notifications
    with SMTP configuration, content formatting, attachments, and retry logic.
    """

    smtp_server: str = None
    smtp_port: int = 25
    username: str = None
    _password: str = None
    recipient_emails: List[str] = []
    from_email: str = None
    footer: str = "This is an automated email. Please do not reply to this email."

    def __str__(self):
        return f"EmailNotification(Server: {self.smtp_server}, Port: {self.smtp_port})"

    def __init__(self, instance_id: str, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance_id = instance_id
        self.contents: List[Any] = []
        self.attachments: List[str] = []
        self.load_config()

    # ------------------------------------------------------------------
    # Password handling
    # ------------------------------------------------------------------

    @property
    def password(self) -> str:
        """Get password."""
        if not self._password:
            return ""
        return base64.urlsafe_b64decode(self._password).decode("utf-8")

    @password.setter
    def password(self, value: str):
        if not value:
            self._password = None
        else:
            self._password = base64.urlsafe_b64encode(value.encode("utf-8")).decode(
                "utf-8"
            )

    # ------------------------------------------------------------------
    # ASSET HANDLING (FIXED)
    # ------------------------------------------------------------------

    @property
    def header_bytes(self) -> Optional[bytes]:
        """
        Returns logo image as raw bytes.
        SAFE: works with MultiplexedPath, zip imports, Docker, uv.
        """
        logo_file_name = Setup().global_constants.get("ASSETS", {}).get("LOGO_FILE", "")
        if not logo_file_name:
            return None

        try:
            asset = Setup().assets_path.joinpath(logo_file_name)
            return asset.read_bytes()
        except FileNotFoundError:
            return None
        except Exception as e:
            Status.WARNING("Failed to load email header image", error=str(e))
            return None

    # ------------------------------------------------------------------
    # CONFIG LOADING
    # ------------------------------------------------------------------

    def load_config(self) -> bool:
        """Load email configuration."""
        try:
            self._load_config()
            return True
        except BaseException as e:
            Status.FAILED(
                "Failed to load email configuration",
                self,
                error=str(e),
                traceback=False,
            )
            return False

    def _load_config(self):
        """Load email configuration."""
        instance = GlobalSettings.instance_by_id(self.instance_id)
        if not instance:
            raise ValueError(f"Instance with ID {self.instance_id} not found")

        if not instance.settings.notification:
            raise ValueError(
                f"No notification settings found for instance {self.instance_id}"
            )

        self.smtp_server = instance.settings.notification.SMTPServer
        self.smtp_port = instance.settings.notification.SMTPPort
        self.username = instance.settings.notification.SMTPUsername
        self.password = instance.settings.notification.SMTPPassword.get_secret_value()
        self.from_email = instance.settings.notification.FromEmail

        if not all([self.smtp_server, self.smtp_port, self.from_email]):
            raise ValueError("Missing required SMTP configuration")

        try:
            instance = Instance(instance_id=self.instance_id)
            self.recipient_emails = list(instance.settings.notification.RecipientEmails)
        except Exception:
            self.recipient_emails = []

        if isinstance(self.recipient_emails, str):
            self.recipient_emails = re.split(r"[;,\s]\s*", self.recipient_emails)

        self.recipient_emails = list(
            {email for email in self.recipient_emails if validators.email(email)}
        )

        if not self.recipient_emails:
            Status.WARNING("No valid recipient emails found")

    # ------------------------------------------------------------------
    # SMTP
    # ------------------------------------------------------------------

    def is_connected(self) -> bool:
        """Check if SMTP server is connected."""
        try:
            return self._is_connected()
        except Exception as e:
            Status.FAILED(
                "SMTP server connection failed", error=str(e), traceback=False
            )
            return False

    def _is_connected(self):
        """Check if SMTP server is connected."""
        server = smtplib.SMTP(self.smtp_server, self.smtp_port)
        server.ehlo()
        server.starttls()
        server.ehlo()
        if self.password:
            server.login(self.username, self.password)
        server.quit()
        Status.INFO("SMTP server connection successful")
        return True

    # ------------------------------------------------------------------
    # CONTENT
    # ------------------------------------------------------------------

    def add_content(self, title: str, content: Any, position: int = None):
        """Add content to email body."""
        if any(content == item for item in self.contents):
            Status.WARNING("Duplicate content found, skipping.")
            return

        title = f"<b>{self._clean_string(title)}</b>"

        if isinstance(content, Status):
            content = content.to_dict()

        if position is not None:
            self.contents.insert(position, title)
            self.contents.insert(position + 1, content)
        else:
            self.contents.extend([title, content])

    def _clean_string(self, data: Any) -> str:
        """Clean string."""
        if not isinstance(data, str):
            return data
        data = data.strip().replace("_", " ")
        return data.capitalize()

    # ------------------------------------------------------------------
    # EMAIL BODY
    # ------------------------------------------------------------------

    def _format_email_body(self) -> Optional[str]:
        """Format email body."""
        if not self.contents:
            Status.NOT_FOUND("No contents to send in email")
            return None

        instance = GlobalSettings.instance_by_id(self.instance_id)
        if not instance:
            Status.NOT_FOUND(f"Instance {self.instance_id} not found")
            return None

        self.add_content(
            "Project Instance",
            {
                "instance_id": self.instance_id,
                "client_name": instance.client_name,
                "project_name": instance.project_name,
            },
            position=0,
        )

        email_body = '<img src="cid:KonaAI Logo" style="width:50%;"><br>'

        for content in self.contents:
            if isinstance(content, str):
                email_body += f"<p>{content}</p>"
            elif isinstance(content, Dict):
                email_body += pd.DataFrame(
                    content.items(), columns=["Key", "Value"]
                ).to_html(index=False, border=0)
            elif isinstance(content, list):
                email_body += "<br>".join(map(str, content))
            elif isinstance(content, pd.DataFrame):
                email_body += content.to_html(index=False, border=0)

            email_body += "<br>"

        email_body += "<hr><p>" + self.footer + "</p>"
        return email_body

    # ------------------------------------------------------------------
    # ATTACHMENTS
    # ------------------------------------------------------------------

    def attach(self, file_path: str):
        """Attach file to email."""
        if not pathlib.Path(file_path).exists():
            Status.NOT_FOUND(f"File not found: {file_path}")
            return
        self.attachments.append(file_path)

    # ------------------------------------------------------------------
    # SEND
    # ------------------------------------------------------------------

    def send(
        self, subject: str, retry_count: int = 3, retry_delay_min: int = 2
    ) -> bool:
        """Send email."""
        if not self.is_connected():
            return False

        msg = MIMEMultipart()
        msg["From"] = self.from_email
        msg["To"] = ",".join(self.recipient_emails)
        msg["Subject"] = f"{subject} [Instance ID {self.instance_id}]"

        # HEADER IMAGE (SAFE)
        if self.header_bytes:
            part = MIMEImage(self.header_bytes, Name="KonaAI Logo")
            part.add_header("Content-ID", "KonaAI Logo")
            msg.attach(part)

        # ATTACHMENTS
        for file_path in self.attachments:
            with open(file_path, "rb") as file:
                part = MIMEApplication(file.read(), Name=pathlib.Path(file_path).name)
                part["Content-Disposition"] = (
                    f'attachment; filename="{pathlib.Path(file_path).name}"'
                )
                msg.attach(part)

        body = self._format_email_body()
        if not body:
            return False

        msg.attach(MIMEText(body, "html"))

        for _ in range(retry_count):
            try:
                self._send_email(msg)
                self.contents.clear()
                self.attachments.clear()
                return True
            except Exception as e:
                Status.FAILED(
                    f"Email send failed. Retrying in {retry_delay_min} minutes",
                    error=str(e),
                )
                time.sleep(retry_delay_min * 60)

        return False

    def _send_email(self, msg):
        """Send email."""
        server = smtplib.SMTP(self.smtp_server, self.smtp_port)
        server.starttls()
        if self.password:
            server.login(self.username, self.password)
        server.sendmail(self.from_email, self.recipient_emails, msg.as_string())
        server.quit()
        Status.INFO("Email sent successfully", recipients=self.recipient_emails)
