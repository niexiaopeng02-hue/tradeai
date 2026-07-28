from datetime import datetime, timezone
import httpx
from app.config import get_settings
from app.services.email_connector.base import AuthenticationError, EmailConnector, EmailConnectorError
from app.services.email_connector.helpers import decode_base64url, decode_mime_header, html_to_text, parse_sender
from app.services.email_connector.models import AttachmentData, IncomingEmail


class GmailConnector(EmailConnector):
    provider = "gmail"
    base_url = "https://gmail.googleapis.com/gmail/v1"

    async def account_email(self) -> str:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{self.base_url}/users/me/profile",
                headers={"Authorization": f"Bearer {self.access_token}"},
            )
        self._raise(response)
        return response.json()["emailAddress"].lower()

    async def fetch_messages(self, cursor: str | None, limit: int) -> tuple[list[IncomingEmail], str | None]:
        headers = {"Authorization": f"Bearer {self.access_token}"}
        params: dict[str, str | int] = {"maxResults": min(limit, 100), "labelIds": "INBOX"}
        if cursor:
            params["q"] = f"after:{int(int(cursor) / 1000)}"
        elif get_settings().email_sync_lookback_days > 0:
            params["q"] = f"newer_than:{get_settings().email_sync_lookback_days}d"
        async with httpx.AsyncClient(timeout=30) as client:
            listing = await client.get(f"{self.base_url}/users/me/messages", headers=headers, params=params)
            self._raise(listing)
            emails: list[IncomingEmail] = []
            newest = int(cursor or 0)
            for item in listing.json().get("messages", [])[:limit]:
                response = await client.get(
                    f"{self.base_url}/users/me/messages/{item['id']}",
                    headers=headers,
                    params={"format": "full"},
                )
                self._raise(response)
                parsed = await self._parse_message(response.json(), client, headers)
                emails.append(parsed)
                newest = max(newest, int(response.json().get("internalDate", 0)))
        return emails, str(newest) if newest else cursor

    async def _parse_message(self, message: dict, client: httpx.AsyncClient, headers: dict) -> IncomingEmail:
        payload = message.get("payload", {})
        header_map = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        sender_email, sender_name = parse_sender(header_map.get("from", ""))
        text_parts: list[str] = []
        html_parts: list[str] = []
        attachments: list[AttachmentData] = []

        async def visit(part: dict):
            mime = part.get("mimeType", "")
            body = part.get("body", {})
            filename = decode_mime_header(part.get("filename", ""))
            if filename and body.get("attachmentId"):
                response = await client.get(
                    f"{self.base_url}/users/me/messages/{message['id']}/attachments/{body['attachmentId']}",
                    headers=headers,
                )
                self._raise(response)
                attachments.append(AttachmentData(filename, mime, decode_base64url(response.json().get("data", ""))))
            elif body.get("data"):
                decoded = decode_base64url(body["data"]).decode("utf-8", errors="replace")
                (html_parts if mime == "text/html" else text_parts).append(decoded)
            for child in part.get("parts", []):
                await visit(child)

        await visit(payload)
        body = "\n".join(text_parts).strip() or html_to_text("\n".join(html_parts))
        received = datetime.fromtimestamp(int(message.get("internalDate", 0)) / 1000, tz=timezone.utc)
        return IncomingEmail(
            external_id=f"gmail:{message['id']}",
            sender_email=sender_email,
            sender_name=sender_name,
            subject=decode_mime_header(header_map.get("subject", "(No subject)"))[:255],
            body=body,
            received_at=received,
            attachments=attachments,
        )

    @staticmethod
    def _raise(response: httpx.Response):
        if response.status_code == 401:
            raise AuthenticationError("Gmail access token expired or was revoked")
        if response.is_error:
            raise EmailConnectorError(f"Gmail API returned HTTP {response.status_code}")
