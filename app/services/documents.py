"""
Extracts text from uploaded financial documents (annual reports, earnings decks,
filings, spreadsheets) so the AI layer can reason over them conversationally.
"""
import os
import pdfplumber
import docx
import openpyxl

MAX_CHARS = 60_000  # keep extracted text within a reasonable context budget


def extract_text(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".pdf":
        return _extract_pdf(file_path)
    if ext in (".docx",):
        return _extract_docx(file_path)
    if ext in (".xlsx", ".xlsm"):
        return _extract_xlsx(file_path)
    if ext in (".txt", ".csv"):
        with open(file_path, "r", errors="ignore") as f:
            return f.read()[:MAX_CHARS]

    return f"[Unsupported file type: {ext}]"


def _extract_pdf(path: str) -> str:
    text_parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            text_parts.append(page_text)
            if sum(len(t) for t in text_parts) > MAX_CHARS:
                break
    return "\n".join(text_parts)[:MAX_CHARS]


def _extract_docx(path: str) -> str:
    d = docx.Document(path)
    return "\n".join(p.text for p in d.paragraphs)[:MAX_CHARS]


def _extract_xlsx(path: str) -> str:
    wb = openpyxl.load_workbook(path, data_only=True)
    lines = []
    for sheet in wb.worksheets:
        lines.append(f"--- Sheet: {sheet.title} ---")
        for row in sheet.iter_rows(values_only=True, max_row=200):
            if any(c is not None for c in row):
                lines.append(", ".join("" if c is None else str(c) for c in row))
        if sum(len(l) for l in lines) > MAX_CHARS:
            break
    return "\n".join(lines)[:MAX_CHARS]


def classify_doc_type(file_name: str, text_snippet: str) -> str:
    name = file_name.lower()
    snippet = text_snippet.lower()
    if "10-k" in name or "annual report" in snippet:
        return "annual_report"
    if "10-q" in name or "quarterly" in snippet:
        return "quarterly_report"
    if "earnings" in name or "earnings call" in snippet:
        return "earnings_presentation"
    if "8-k" in name or "sec" in snippet:
        return "sec_filing"
    if ext_is_spreadsheet(name):
        return "spreadsheet"
    return "other"


def ext_is_spreadsheet(name: str) -> bool:
    return name.endswith((".xlsx", ".xlsm", ".csv"))
