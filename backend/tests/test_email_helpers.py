from urllib.parse import parse_qs, urlparse

from app.config import get_settings
from app.services.email_connector.helpers import decode_base64url, html_to_text, parse_sender
from app.services.oauth_service import (
    GMAIL_READONLY_SCOPE, decode_gmail_state, gmail_authorization_url,
)


def test_email_normalization_helpers():
    assert decode_base64url("SGVsbG8") == b"Hello"
    assert parse_sender("Thomas Mueller <thomas@example.de>") == ("thomas@example.de", "Thomas Mueller")
    assert html_to_text("<p>Hello <b>sales</b></p><script>bad()</script>") == "Hello sales"


def test_gmail_oauth_url_has_signed_state_and_offline_access():
    settings = get_settings()
    previous = (
        settings.gmail_client_id, settings.gmail_client_secret,
        settings.gmail_redirect_uri,
    )
    settings.gmail_client_id = "gmail-client"
    settings.gmail_client_secret = "gmail-secret"
    settings.gmail_redirect_uri = "http://localhost:8080/api/email/oauth/gmail/callback"
    try:
        query = parse_qs(urlparse(gmail_authorization_url(42)).query)
        assert query["scope"] == [GMAIL_READONLY_SCOPE]
        assert query["access_type"] == ["offline"]
        assert query["prompt"] == ["consent"]
        assert query["redirect_uri"] == [settings.gmail_redirect_uri]
        assert decode_gmail_state(query["state"][0]) == 42
    finally:
        (
            settings.gmail_client_id, settings.gmail_client_secret,
            settings.gmail_redirect_uri,
        ) = previous
