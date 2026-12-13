from decimal import Decimal

import pandas as pd
import pytest

from app.pipeline.ingest import CorruptFileError
from app.pipeline.spreadsheet import extract_invoices, parse_money, read_sheets


def test_csv_rows_become_invoices(tmp_path):
    p = tmp_path / "ledger.csv"
    p.write_text("Invoice No,Vendor,Date,Net Amount,VAT,Total,Currency\n"
                 "INV-1001,ACME Supplies Ltd,2025-03-14,120.00,24.00,144.00,EUR\n"
                 "INV-1002,Initech,2025-03-15,\"1,000.00\",200,\"1,200.00\",USD\n")
    [sheet] = read_sheets(str(p), "csv")
    rows = extract_invoices(sheet)
    assert len(rows) == 2
    assert rows[0].values["invoice_number"] == "INV-1001"
    assert rows[0].values["supplier_name"] == "ACME Supplies Ltd"
    assert rows[1].values["subtotal"] == Decimal("1000.00")
    assert rows[1].row_index == 3


def test_xlsx_multiple_sheets_and_offset_header(tmp_path):
    p = tmp_path / "book.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame([["Q1 ledger", None, None], [None, None, None],
                      ["Invoice #", "Supplier", "Grand Total"], ["A-1", "ACME", "10.50"]]
                     ).to_excel(w, sheet_name="Ledger", header=False, index=False)
        pd.DataFrame({"note": ["hello"]}).to_excel(w, sheet_name="Notes", index=False)
    sheets = read_sheets(str(p), "xlsx")
    assert [s.name for s in sheets] == ["Ledger", "Notes"]
    rows = extract_invoices(sheets[0])
    assert len(rows) == 1 and rows[0].values["total"] == Decimal("10.50")
    assert extract_invoices(sheets[1]) == []


def test_corrupted_workbook(tmp_path):
    p = tmp_path / "bad.xlsx"
    p.write_bytes(b"PK\x03\x04 definitely not a workbook")
    with pytest.raises(CorruptFileError):
        read_sheets(str(p), "xlsx")


@pytest.mark.parametrize("raw,expected", [
    ("1,234.56", Decimal("1234.56")), ("1.234,56", Decimal("1234.56")), ("€ 99,90", Decimal("99.90")),
    ("(50.00)", Decimal("-50.00")), ("", None), ("n/a", None), ("abc", None),
])
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected
