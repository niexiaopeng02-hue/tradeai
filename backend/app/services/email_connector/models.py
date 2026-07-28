from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class AttachmentData:
    filename: str
    content_type: str
    content: bytes


@dataclass
class IncomingEmail:
    external_id: str
    sender_email: str
    sender_name: str
    subject: str
    body: str
    received_at: datetime
    attachments: list[AttachmentData] = field(default_factory=list)
