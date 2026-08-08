"""
Tool definitions for the Claude tool-use loop. Each tool maps to a real service
function. Keeping the schema + dispatch together makes it easy to add new
capabilities without touching the agent loop itself.
"""
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.models import User, WatchlistItem, Alert, Reminder, Integration, Document
from app.services import financial_data, documents as doc_service
from app.services.integrations import google_oauth, gmail, calendar as gcal, drive, sheets

TOOL_SCHEMAS = [
    {
        "name": "get_stock_quote",
        "description": "Get the current price and day change for a stock ticker.",
        "input_schema": {"type": "object", "properties": {
            "symbol": {"type": "string", "description": "Ticker symbol, e.g. AAPL"}
        }, "required": ["symbol"]},
    },
    {
        "name": "get_company_overview",
        "description": "Get business summary, sector, fundamentals, and analyst rating for a company.",
        "input_schema": {"type": "object", "properties": {
            "symbol": {"type": "string"}
        }, "required": ["symbol"]},
    },
    {
        "name": "get_recent_news",
        "description": "Get recent news headlines for a ticker — use to explain why a stock moved.",
        "input_schema": {"type": "object", "properties": {
            "symbol": {"type": "string"}
        }, "required": ["symbol"]},
    },
    {
        "name": "compare_companies",
        "description": "Get fundamentals for multiple companies side by side for comparison.",
        "input_schema": {"type": "object", "properties": {
            "symbols": {"type": "array", "items": {"type": "string"}}
        }, "required": ["symbols"]},
    },
    {
        "name": "get_market_indices",
        "description": "Get a snapshot of major market indices (S&P 500, Nasdaq, Dow, Nifty 50).",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_sec_filings",
        "description": "Get recent SEC filings for a company.",
        "input_schema": {"type": "object", "properties": {
            "symbol_or_company": {"type": "string"}
        }, "required": ["symbol_or_company"]},
    },
    {
        "name": "add_watchlist_item",
        "description": "Add a ticker, company, or topic to the user's watchlist for monitoring.",
        "input_schema": {"type": "object", "properties": {
            "symbol_or_topic": {"type": "string"},
            "kind": {"type": "string", "enum": ["ticker", "topic", "sector"]},
            "notify_on": {"type": "array", "items": {"type": "string"}},
        }, "required": ["symbol_or_topic", "kind"]},
    },
    {
        "name": "create_price_alert",
        "description": "Create an alert that fires when a stock moves more than a % threshold in a day.",
        "input_schema": {"type": "object", "properties": {
            "symbol": {"type": "string"},
            "threshold_pct": {"type": "number"},
            "description": {"type": "string"},
        }, "required": ["symbol", "threshold_pct", "description"]},
    },
    {
        "name": "create_reminder",
        "description": "Create a one-off reminder for a future point in time.",
        "input_schema": {"type": "object", "properties": {
            "description": {"type": "string"},
            "remind_at_iso": {"type": "string", "description": "ISO 8601 UTC datetime"},
        }, "required": ["description", "remind_at_iso"]},
    },
    {
        "name": "update_user_profile",
        "description": "Save or update onboarding profile fields as the user shares them (role, sectors followed, briefing time, additional verticals). Call this naturally during onboarding or whenever the user reveals a durable preference.",
        "input_schema": {"type": "object", "properties": {
            "role": {"type": "string"},
            "sectors_followed": {"type": "array", "items": {"type": "string"}},
            "briefing_time": {"type": "string", "description": "HH:MM 24h local time"},
            "additional_verticals": {"type": "array", "items": {"type": "string"}},
            "onboarding_stage": {"type": "string"},
        }},
    },
    {
        "name": "update_memory_notes",
        "description": "Store a short freeform personalization note learned from conversation (e.g. 'prefers concise answers', 'often asks about semiconductor supply chains').",
        "input_schema": {"type": "object", "properties": {
            "key": {"type": "string"},
            "value": {"type": "string"},
        }, "required": ["key", "value"]},
    },
    {
        "name": "offer_integration_connection",
        "description": "Generate a one-click auth link for the user to connect Gmail, Google Calendar, Google Drive, or Google Sheets. Only call this after the user shows interest in connecting.",
        "input_schema": {"type": "object", "properties": {
            "provider": {"type": "string", "enum": ["gmail", "google_calendar", "google_drive", "google_sheets"]},
        }, "required": ["provider"]},
    },
    {
        "name": "search_emails",
        "description": "Search the user's connected Gmail for messages matching a query. Requires Gmail to already be connected.",
        "input_schema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Gmail search syntax, e.g. 'Tesla earnings'"}
        }, "required": ["query"]},
    },
    {
        "name": "list_calendar_events",
        "description": "List the user's upcoming calendar events. Requires Google Calendar to already be connected.",
        "input_schema": {"type": "object", "properties": {
            "hours_ahead": {"type": "integer"}
        }},
    },
    {
        "name": "create_calendar_event",
        "description": "Create a calendar event/meeting. Requires Google Calendar to already be connected.",
        "input_schema": {"type": "object", "properties": {
            "summary": {"type": "string"},
            "start_iso": {"type": "string"},
            "end_iso": {"type": "string"},
            "attendees": {"type": "array", "items": {"type": "string"}},
            "description": {"type": "string"},
        }, "required": ["summary", "start_iso", "end_iso"]},
    },
    {
        "name": "search_drive_files",
        "description": "Search the user's Google Drive for a document by name/keyword. Requires Drive to already be connected.",
        "input_schema": {"type": "object", "properties": {
            "query_text": {"type": "string"}
        }, "required": ["query_text"]},
    },
    {
        "name": "read_google_sheet",
        "description": "Read values from a connected Google Sheet for analysis. Requires Sheets to already be connected.",
        "input_schema": {"type": "object", "properties": {
            "spreadsheet_id": {"type": "string"},
            "range_name": {"type": "string"},
        }, "required": ["spreadsheet_id"]},
    },
    {
        "name": "get_latest_uploaded_document",
        "description": "Retrieve the text of the user's most recently uploaded document (report, filing, deck) to answer questions about it.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


def _get_integration(session: Session, user: User, provider: str) -> Integration | None:
    return (
        session.query(Integration)
        .filter(Integration.user_id == user.id, Integration.provider == provider,
                Integration.status == "connected")
        .first()
    )


def dispatch(session: Session, user: User, tool_name: str, tool_input: dict) -> dict:
    """Executes a tool call and returns a JSON-serializable result for Claude."""

    if tool_name == "get_stock_quote":
        return financial_data.get_quote(tool_input["symbol"])

    if tool_name == "get_company_overview":
        return financial_data.get_company_overview(tool_input["symbol"])

    if tool_name == "get_recent_news":
        return {"news": financial_data.get_recent_news(tool_input["symbol"])}

    if tool_name == "compare_companies":
        return {"companies": financial_data.compare_companies(tool_input["symbols"])}

    if tool_name == "get_market_indices":
        return financial_data.get_market_indices()

    if tool_name == "get_sec_filings":
        return {"filings": financial_data.get_sec_filings(tool_input["symbol_or_company"])}

    if tool_name == "add_watchlist_item":
        item = WatchlistItem(
            user_id=user.id,
            symbol_or_topic=tool_input["symbol_or_topic"],
            kind=tool_input.get("kind", "ticker"),
            notify_on=tool_input.get("notify_on", []),
        )
        session.add(item)
        session.flush()
        return {"status": "added", "item": tool_input["symbol_or_topic"]}

    if tool_name == "create_price_alert":
        alert = Alert(
            user_id=user.id,
            symbol=tool_input["symbol"],
            threshold_pct=tool_input["threshold_pct"],
            description=tool_input["description"],
        )
        session.add(alert)
        session.flush()
        return {"status": "created", "alert": tool_input["description"]}

    if tool_name == "create_reminder":
        remind_at = datetime.fromisoformat(tool_input["remind_at_iso"].replace("Z", "+00:00")).replace(tzinfo=None)
        reminder = Reminder(user_id=user.id, description=tool_input["description"], remind_at=remind_at)
        session.add(reminder)
        session.flush()
        return {"status": "scheduled", "remind_at": tool_input["remind_at_iso"]}

    if tool_name == "update_user_profile":
        for field in ("role", "sectors_followed", "briefing_time", "additional_verticals", "onboarding_stage"):
            if field in tool_input and tool_input[field] not in (None, ""):
                setattr(user, field, tool_input[field])
        session.flush()
        return {"status": "profile_updated"}

    if tool_name == "update_memory_notes":
        notes = dict(user.memory_notes or {})
        notes[tool_input["key"]] = tool_input["value"]
        user.memory_notes = notes
        session.flush()
        return {"status": "noted"}

    if tool_name == "offer_integration_connection":
        provider = tool_input["provider"]
        integration = _get_integration(session, user, provider)
        if integration:
            return {"status": "already_connected"}
        try:
            url = google_oauth.build_auth_url(provider, user.telegram_id)
        except FileNotFoundError:
            return {"status": "error", "message": "Google credentials.json not configured on the server yet."}
        existing = session.query(Integration).filter(
            Integration.user_id == user.id, Integration.provider == provider
        ).first()
        if not existing:
            session.add(Integration(user_id=user.id, provider=provider, status="pending"))
        return {"status": "auth_link_ready", "auth_url": url}

    if tool_name == "search_emails":
        integ = _get_integration(session, user, "gmail")
        if not integ:
            return {"status": "not_connected", "message": "Gmail isn't connected yet."}
        return {"emails": gmail.search_emails(integ.credentials_json, tool_input["query"])}

    if tool_name == "list_calendar_events":
        integ = _get_integration(session, user, "google_calendar")
        if not integ:
            return {"status": "not_connected", "message": "Google Calendar isn't connected yet."}
        return {"events": gcal.list_upcoming_events(integ.credentials_json, tool_input.get("hours_ahead", 48))}

    if tool_name == "create_calendar_event":
        integ = _get_integration(session, user, "google_calendar")
        if not integ:
            return {"status": "not_connected", "message": "Google Calendar isn't connected yet."}
        return gcal.create_event(
            integ.credentials_json, tool_input["summary"], tool_input["start_iso"],
            tool_input["end_iso"], tool_input.get("attendees"), tool_input.get("description", ""),
        )

    if tool_name == "search_drive_files":
        integ = _get_integration(session, user, "google_drive")
        if not integ:
            return {"status": "not_connected", "message": "Google Drive isn't connected yet."}
        return {"files": drive.search_files(integ.credentials_json, tool_input["query_text"])}

    if tool_name == "read_google_sheet":
        integ = _get_integration(session, user, "google_sheets")
        if not integ:
            return {"status": "not_connected", "message": "Google Sheets isn't connected yet."}
        values = sheets.read_sheet_values(
            integ.credentials_json, tool_input["spreadsheet_id"], tool_input.get("range_name", "A1:Z200")
        )
        return {"data": sheets.values_to_text(values)}

    if tool_name == "get_latest_uploaded_document":
        doc = (
            session.query(Document)
            .filter(Document.user_id == user.id)
            .order_by(Document.created_at.desc())
            .first()
        )
        if not doc:
            return {"status": "none_found"}
        return {"file_name": doc.file_name, "doc_type": doc.doc_type, "text": doc.extracted_text[:20000]}

    return {"error": f"Unknown tool {tool_name}"}
