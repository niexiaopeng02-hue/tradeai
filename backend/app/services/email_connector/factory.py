from app.services.email_connector.base import EmailConnector
from app.services.email_connector.gmail import GmailConnector
from app.services.email_connector.outlook import OutlookConnector


def create_connector(provider: str, access_token: str) -> EmailConnector:
    connectors = {"gmail": GmailConnector, "outlook": OutlookConnector}
    if provider not in connectors:
        raise ValueError(f"Unsupported email provider: {provider}")
    return connectors[provider](access_token)
