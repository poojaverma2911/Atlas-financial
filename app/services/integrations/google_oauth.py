"""
Shared OAuth 2.0 flow for all Google integrations (Gmail, Calendar, Drive, Sheets).

Flow:
1. Bot offers connection during onboarding or on request -> generates an auth URL.
2. User opens the link, approves scopes in browser.
3. Google redirects to our FastAPI callback, which exchanges the code for tokens
   and stores them against the user's Integration row.

Requires a Google Cloud OAuth Client (credentials.json) — see .env.example.
"""
import json
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials

from app.config import settings

SCOPES = {
    "gmail": ["https://www.googleapis.com/auth/gmail.readonly"],
    "google_calendar": [
        "https://www.googleapis.com/auth/calendar.readonly",
        "https://www.googleapis.com/auth/calendar.events",
    ],
    "google_drive": ["https://www.googleapis.com/auth/drive.readonly"],
    "google_sheets": ["https://www.googleapis.com/auth/spreadsheets.readonly"],
}


def build_auth_url(provider: str, telegram_id: str) -> str:
    """Generates a per-user Google consent URL for the given provider."""
    flow = Flow.from_client_secrets_file(
        settings.google_client_secrets_file,
        scopes=SCOPES[provider],
        redirect_uri=settings.google_oauth_redirect_uri,
    )
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
        state=json.dumps({"telegram_id": telegram_id, "provider": provider}),
    )
    return auth_url


def exchange_code_for_credentials(provider: str, code: str) -> Credentials:
    flow = Flow.from_client_secrets_file(
        settings.google_client_secrets_file,
        scopes=SCOPES[provider],
        redirect_uri=settings.google_oauth_redirect_uri,
    )
    flow.fetch_token(code=code)
    return flow.credentials


def credentials_to_json(creds: Credentials) -> str:
    return creds.to_json()


def credentials_from_json(data: str) -> Credentials:
    return Credentials.from_authorized_user_info(json.loads(data))
