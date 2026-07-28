from datetime import datetime, timedelta, timezone
import base64
import httpx
from app.config import get_settings
from app.services.email_connector.base import AuthenticationError, EmailConnector, EmailConnectorError
from app.services.email_connector.helpers import html_to_text
from app.services.email_connector.models import AttachmentData, IncomingEmail


class OutlookConnector(EmailConnector):
    provider = "outlook"
    base_url = "https://graph.microsoft.com/v1.0"

    async def account_email(self) -> str:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{self.base_url}/me",
                headers={"Authorization": f"Bearer {self.access_token}"},
                params={"$select": "mail,userPrincipalName"},
            )
        self._raise(response)
        data = response.json()
        return (data.get("mail") or data["userPrincipalName"]).lower()

    async def fetch_messages(self, cursor: str | None, limit: int) -> tuple[list[IncomingEmail], str | None]:
        headers = {"Authorization": f"Bearer {self.access_token}"}
        params: dict[str, str | int] = {
            "$top": min(limit, 100),
            "$orderby": "receivedDateTime desc",
            "$select": "id,subject,from,body,receivedDateTime,hasAttachments",
        }
        if cursor:
            params["$filter"] = f"receivedDateTime gt {cursor}"
        elif get_settings().email_sync_lookback_days > 0:
            start = datetime.now(timezone.utc) - timedelta(
                days=get_settings().email_sync_lookback_days
            )
            params["$filter"] = f"receivedDateTime ge {start.isoformat().replace('+00:00', 'Z')}"
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{self.base_url}/me/mailFolders/inbox/messages", headers=headers, params=params)
            self._raise(response)
            messages = []
            newest = cursor
            for raw in response.json().get("value", [])[:limit]:
                address = raw.get("from", {}).get("emailAddress", {})
                received = raw.get("receivedDateTime")
                attachments = await self._attachments(client, headers, raw["id"]) if raw.get("hasAttachments") else []
                content = raw.get("body", {}).get("content", "")
                if raw.get("body", {}).get("contentType", "").lower() == "html":
                    content = html_to_text(content)
                messages.append(IncomingEmail(
                    external_id=f"outlook:{raw['id']}",
                    sender_email=address.get("address", "").lower(),
                    sender_name=address.get("name") or address.get("address", "").split("@")[0],
                    subject=(raw.get("subject") or "(No subject)")[:255],
                    body=content,
                    received_at=datetime.fromisoformat(received.replace("Z", "+00:00")) if received else datetime.now(timezone.utc),
                    attachments=attachments,
                ))
                newest = max(newest or "", received or "")
        return messages, newest

    async def _attachments(self, client: httpx.AsyncClient, headers: dict, message_id: str) -> list[AttachmentData]:
        response = await client.get(
            f"{self.base_url}/me/messages/{message_id}/attachments",
            headers=headers,
            params={"$select": "name,contentType,contentBytes,size,isInline"},
        )
        self._raise(response)
        return [
            AttachmentData(
                filename=item.get("name", "attachment"),
                content_type=item.get("contentType", "application/octet-stream"),
                content=base64.b64decode(item.get("contentBytes", "")),
            )
            for item in response.json().get("value", [])
            if item.get("contentBytes") and not item.get("isInline")
        ]

    @staticmethod
    def _raise(response: httpx.Response):
        if response.status_code == 401:
            raise AuthenticationError("Outlook access token expired or was revoked")
        if response.is_error:
            raise EmailConnectorError(f"Microsoft Graph returned HTTP {response.status_code}")
