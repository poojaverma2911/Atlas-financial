"""Google Drive: locate financial documents the user references conversationally."""
from googleapiclient.discovery import build
from .google_oauth import credentials_from_json


def search_files(credentials_json: str, query_text: str, limit: int = 8) -> list[dict]:
    creds = credentials_from_json(credentials_json)
    service = build("drive", "v3", credentials=creds)

    q = f"name contains '{query_text}' and trashed = false"
    results = service.files().list(
        q=q, pageSize=limit, fields="files(id, name, mimeType, webViewLink, modifiedTime)"
    ).execute()
    return results.get("files", [])


def download_text_export(credentials_json: str, file_id: str) -> str:
    """Exports a Google Doc/Sheet as plain text for the AI layer to read."""
    creds = credentials_from_json(credentials_json)
    service = build("drive", "v3", credentials=creds)
    data = service.files().export(fileId=file_id, mimeType="text/plain").execute()
    return data.decode("utf-8", errors="ignore") if isinstance(data, bytes) else str(data)
