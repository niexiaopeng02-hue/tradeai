import base64
import html
import re
from email.header import decode_header
from email.utils import parseaddr


def decode_base64url(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def decode_mime_header(value: str) -> str:
    parts = []
    for content, encoding in decode_header(value or ""):
        parts.append(content.decode(encoding or "utf-8", errors="replace") if isinstance(content, bytes) else content)
    return "".join(parts)


def parse_sender(value: str) -> tuple[str, str]:
    name, address = parseaddr(decode_mime_header(value))
    return address.lower(), name or address.split("@")[0]


def html_to_text(value: str) -> str:
    value = re.sub(r"(?is)<(script|style).*?>.*?</\1>", "", value)
    value = re.sub(r"(?i)<br\s*/?>", "\n", value)
    value = re.sub(r"(?i)</p>", "\n", value)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(re.sub(r"<[^>]+>", "", value))).strip()
