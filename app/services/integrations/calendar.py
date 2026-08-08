"""Google Calendar: upcoming events, meeting creation, meeting-prep context."""
from datetime import datetime, timedelta
from googleapiclient.discovery import build
from .google_oauth import credentials_from_json


def list_upcoming_events(credentials_json: str, hours_ahead: int = 48) -> list[dict]:
    creds = credentials_from_json(credentials_json)
    service = build("calendar", "v3", credentials=creds)

    now = datetime.utcnow().isoformat() + "Z"
    later = (datetime.utcnow() + timedelta(hours=hours_ahead)).isoformat() + "Z"

    events = service.events().list(
        calendarId="primary", timeMin=now, timeMax=later,
        singleEvents=True, orderBy="startTime",
    ).execute().get("items", [])

    return [{
        "id": e.get("id"),
        "summary": e.get("summary", "(no title)"),
        "start": e.get("start", {}).get("dateTime", e.get("start", {}).get("date")),
        "attendees": [a.get("email") for a in e.get("attendees", [])],
        "description": e.get("description", ""),
    } for e in events]


def create_event(credentials_json: str, summary: str, start_iso: str, end_iso: str,
                  attendees: list[str] | None = None, description: str = "") -> dict:
    creds = credentials_from_json(credentials_json)
    service = build("calendar", "v3", credentials=creds)

    body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start_iso},
        "end": {"dateTime": end_iso},
    }
    if attendees:
        body["attendees"] = [{"email": a} for a in attendees]

    created = service.events().insert(calendarId="primary", body=body).execute()
    return {"id": created.get("id"), "htmlLink": created.get("htmlLink")}
