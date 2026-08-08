"""Google Sheets: pull spreadsheet data so Claude can spot trends/anomalies conversationally."""
from googleapiclient.discovery import build
from .google_oauth import credentials_from_json


def read_sheet_values(credentials_json: str, spreadsheet_id: str, range_name: str = "A1:Z200") -> list[list]:
    creds = credentials_from_json(credentials_json)
    service = build("sheets", "v4", credentials=creds)
    result = service.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id, range=range_name
    ).execute()
    return result.get("values", [])


def values_to_text(values: list[list], max_rows: int = 200) -> str:
    """Flattens sheet rows into a compact text table for the AI context window."""
    lines = [", ".join(str(c) for c in row) for row in values[:max_rows]]
    return "\n".join(lines)
