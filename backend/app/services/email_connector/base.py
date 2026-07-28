from abc import ABC, abstractmethod
from app.services.email_connector.models import IncomingEmail


class EmailConnectorError(RuntimeError):
    pass


class AuthenticationError(EmailConnectorError):
    pass


class EmailConnector(ABC):
    provider: str

    def __init__(self, access_token: str):
        self.access_token = access_token

    @abstractmethod
    async def account_email(self) -> str:
        """Return the provider-authenticated mailbox address."""

    @abstractmethod
    async def fetch_messages(self, cursor: str | None, limit: int) -> tuple[list[IncomingEmail], str | None]:
        """Return normalized inbox messages and the next incremental cursor."""
