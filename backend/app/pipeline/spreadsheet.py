"""Spreadsheet parsing (CSV, XLSX, XLS). Every sheet is kept; rows that look like invoices become records.

No LLM is used here: spreadsheet columns are already structured, so a header-synonym map is faster,
free and exact. Unmapped sheets are still stored as text so they stay searchable.
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import pandas as pd

from app.pipeline.ingest import CorruptFileError

HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "invoice_number": ("invoice number", "invoice no", "invoice #", "invoice_no", "inv no", "inv #", "invoice id", "bill no", "invoice"),
    "invoice_date": ("invoice date", "date", "bill date", "issue date"),
    "supplier_name": ("supplier", "vendor", "supplier name", "vendor name", "seller", "from"),
    "customer_name": ("customer", "client", "customer name", "bill to", "buyer"),
    "subtotal": ("subtotal", "sub total", "net amount", "net", "amount before tax"),
    "tax": ("tax", "vat", "gst", "tax amount", "vat amount", "sales tax"),
    "total": ("total", "grand total", "total amount", "amount due", "gross amount", "invoice total"),
    "currency": ("currency", "ccy", "cur"),
}
MONEY_FIELDS = {"subtotal", "tax", "total"}


@dataclass
class Sheet:
    name: str
    frame: pd.DataFrame
    header_row: int | None
    column_map: dict[str, str] = field(default_factory=dict)  # field -> column name


@dataclass
class SpreadsheetInvoice:
    sheet_name: str
    row_index: int  # 1-based row in the original sheet
    values: dict


def _norm(s: object) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower().replace("_", " "))


def map_columns(columns: list[object]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    normed = {_norm(c): c for c in columns if str(c).strip() and not str(c).startswith("Unnamed")}
    for fld, synonyms in HEADER_SYNONYMS.items():
        for syn in synonyms:  # synonyms are ordered most -> least specific
            if syn in normed and normed[syn] not in mapping.values():
                mapping[fld] = normed[syn]
                break
    return mapping


def _find_header_row(raw: pd.DataFrame, scan_rows: int = 15) -> int | None:
    """Headers are often not on row 1 (titles, logos, blank rows). Pick the row matching most synonyms."""
    best, best_hits = None, 1
    for i in range(min(scan_rows, len(raw))):
        hits = len(map_columns(list(raw.iloc[i].values)))
        if hits > best_hits:
            best, best_hits = i, hits
    return best


def read_sheets(path: str, file_type: str) -> list[Sheet]:
    try:
        if file_type == "csv":
            try:
                raws = {"csv": pd.read_csv(path, header=None, dtype=str, sep=None, engine="python")}
            except UnicodeDecodeError:
                raws = {"csv": pd.read_csv(path, header=None, dtype=str, sep=None, engine="python", encoding="latin-1")}
        else:
            engine = "openpyxl" if file_type == "xlsx" else "xlrd"
            raws = pd.read_excel(path, sheet_name=None, header=None, dtype=str, engine=engine)
    except pd.errors.EmptyDataError as e:
        raise CorruptFileError("Spreadsheet is empty") from e
    except Exception as e:
        raise CorruptFileError(f"Cannot read spreadsheet: {e}") from e

    sheets: list[Sheet] = []
    for name, raw in raws.items():
        raw = raw.dropna(how="all").dropna(axis=1, how="all")
        if raw.empty:
            sheets.append(Sheet(str(name), raw, None))
            continue
        hdr = _find_header_row(raw)
        if hdr is None:
            sheets.append(Sheet(str(name), raw.reset_index(drop=True), None))
            continue
        frame = raw.iloc[hdr + 1:].copy()
        frame.columns = [str(c).strip() if pd.notna(c) else f"col_{j}" for j, c in enumerate(raw.iloc[hdr].values)]
        frame.attrs["first_data_row"] = int(raw.index[hdr]) + 2  # 1-based row number of first data row
        sheets.append(Sheet(str(name), frame, hdr, map_columns(list(frame.columns))))
    return sheets


def parse_money(value: object) -> Decimal | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip()
    if not s or s.lower() in {"nan", "none", "-", "n/a"}:
        return None
    negative = s.startswith("(") and s.endswith(")")
    s = re.sub(r"[^\d,.\-]", "", s)
    if s.count(",") and s.count("."):
        # 1,234.56 vs 1.234,56: the last separator is the decimal one
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif s.count(",") == 1 and len(s.split(",")[1]) == 2:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return -d if negative else d


def extract_invoices(sheet: Sheet) -> list[SpreadsheetInvoice]:
    """Rows become invoice records only if the sheet has an invoice-number column and a money column."""
    cm = sheet.column_map
    if "invoice_number" not in cm or not (MONEY_FIELDS & cm.keys()):
        return []
    out: list[SpreadsheetInvoice] = []
    first = sheet.frame.attrs.get("first_data_row", 2)
    for offset, (_, row) in enumerate(sheet.frame.iterrows()):
        number = row.get(cm["invoice_number"])
        if number is None or pd.isna(number) or not str(number).strip():
            continue
        values: dict = {}
        for fld, col in cm.items():
            v = row.get(col)
            if fld in MONEY_FIELDS:
                values[fld] = parse_money(v)
            else:
                values[fld] = None if v is None or pd.isna(v) else str(v).strip()
        out.append(SpreadsheetInvoice(sheet.name, first + offset, values))
    return out


def sheet_to_text(sheet: Sheet, max_rows: int = 5000) -> str:
    """Plain-text rendering used for keyword and semantic search."""
    frame = sheet.frame.head(max_rows).fillna("")
    return f"[SHEET {sheet.name}]\n" + frame.to_csv(index=False)
