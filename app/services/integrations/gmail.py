"""Gmail: search + read messages, used for 'search my emails about X' and meeting prep."""
import base64
from googleapiclient.discovery import build
from .google_oauth import credentials_from_json


def search_emails(credentials_json: str, query: str, limit: int = 8) -> list[dict]:
    """query uses normal Gmail search syntax, e.g. 'Tesla earnings after:2026/07/01'."""
    creds = credentials_from_json(credentials_json)
    service = build("gmail", "v1", credentials=creds)

    results = service.users().messages().list(userId="me", q=query, maxResults=limit).execute()
    messages = results.get("messages", [])

    out = []
    for m in messages:
        msg = service.users().messages().get(userId="me", id=m["id"], format="metadata",
                                               metadataHeaders=["Subject", "From", "Date"]).execute()
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        out.append({
            "id": m["id"],
            "subject": headers.get("Subject", ""),
            "from": headers.get("From", ""),
            "date": headers.get("Date", ""),
            "snippet": msg.get("snippet", ""),
        })
    return out


def get_email_body(credentials_json: str, message_id: str) -> str:
    creds = credentials_from_json(credentials_json)
    service = build("gmail", "v1", credentials=creds)
    msg = service.users().messages().get(userId="me", id=message_id, format="full").execute()

    def _walk(parts):
        for p in parts:
            if p.get("mimeType") == "text/plain" and "data" in p.get("body", {}):
                return base64.urlsafe_b64decode(p["body"]["data"]).decode("utf-8", errors="ignore")
            if "parts" in p:
                r = _walk(p["parts"])
                if r:
                    return r
        return ""

    payload = msg.get("payload", {})
    if "data" in payload.get("body", {}):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="ignore")
    return _walk(payload.get("parts", []))
