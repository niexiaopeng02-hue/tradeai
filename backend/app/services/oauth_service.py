from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from jose import JWTError, jwt

from app.config import get_settings
from app.services.email_connector.base import AuthenticationError

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


def gmail_authorization_url(user_id: int) -> str:
    settings = get_settings()
    if not settings.gmail_client_id or not settings.gmail_client_secret:
        raise AuthenticationError("Gmail OAuth client is not configured")
    state = jwt.encode(
        {
            "uid": user_id,
            "provider": "gmail",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        settings.secret_key,
        algorithm="HS256",
    )
    params = {
        "client_id": settings.gmail_client_id,
        "redirect_uri": settings.gmail_redirect_uri,
        "response_type": "code",
        "scope": GMAIL_READONLY_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


def decode_gmail_state(state: str) -> int:
    try:
        payload = jwt.decode(state, get_settings().secret_key, algorithms=["HS256"])
    except JWTError as exc:
        raise AuthenticationError("Invalid or expired Gmail OAuth state") from exc
    if payload.get("provider") != "gmail" or not isinstance(payload.get("uid"), int):
        raise AuthenticationError("Invalid Gmail OAuth state")
    return payload["uid"]


async def exchange_gmail_code(code: str) -> tuple[str, str | None]:
    settings = get_settings()
    if not settings.gmail_client_id or not settings.gmail_client_secret:
        raise AuthenticationError("Gmail OAuth client is not configured")
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.gmail_client_id,
                "client_secret": settings.gmail_client_secret,
                "code": code,
                "redirect_uri": settings.gmail_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
    if response.is_error:
        try:
            provider_error = response.json().get("error", "unknown_error")
        except ValueError:
            provider_error = "invalid_response"
        raise AuthenticationError(
            f"Gmail authorization code exchange failed ({provider_error})"
        )
    payload = response.json()
    access_token = payload.get("access_token")
    if not access_token:
        raise AuthenticationError("Gmail did not return an access token")
    return access_token, payload.get("refresh_token")


async def refresh_access_token(provider: str, refresh_token: str) -> tuple[str, str | None]:
    settings = get_settings()
    if provider == "gmail":
        url = "https://oauth2.googleapis.com/token"
        data = {
            "client_id": settings.gmail_client_id,
            "client_secret": settings.gmail_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    elif provider == "outlook":
        url = f"https://login.microsoftonline.com/{settings.outlook_tenant}/oauth2/v2.0/token"
        data = {
            "client_id": settings.outlook_client_id,
            "client_secret": settings.outlook_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
            "scope": "offline_access Mail.Read User.Read",
        }
    else:
        raise AuthenticationError("Unsupported email provider")
    if not data["client_id"]:
        raise AuthenticationError(f"{provider.title()} OAuth client is not configured")
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, data=data)
    if response.is_error:
        raise AuthenticationError(f"{provider.title()} token refresh failed")
    payload = response.json()
    return payload["access_token"], payload.get("refresh_token")
