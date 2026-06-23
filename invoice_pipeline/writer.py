from pathlib import Path

import openpyxl
from openpyxl.styles import PatternFill

from invoice_pipeline.models import SMSItem, PricedRow

# Column indices (1-based) for the standard SMS layout.
COL_QTY, COL_PART, COL_DESC, COL_UNIT, COL_EXT = 1, 2, 3, 4, 5
COL_STATUS, COL_SOURCE, COL_METHOD, COL_NOTES = 6, 7, 8, 9
HEADER_ROW = 1

HIGHLIGHT = PatternFill("solid", fgColor="FFF2A8")  # soft yellow for review rows


def _needs_highlight(row: PricedRow) -> bool:
    return row.status != "PRICED" or "CNY" in (row.notes or "")


def read_sms_items(path) -> list[SMSItem]:
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb.active
    items: list[SMSItem] = []
    for r in range(HEADER_ROW + 1, ws.max_row + 1):
        qty = ws.cell(row=r, column=COL_QTY).value
        part = ws.cell(row=r, column=COL_PART).value
        desc = ws.cell(row=r, column=COL_DESC).value
        if qty is None and not part and not desc:
            continue
        items.append(SMSItem(row=r, quantity=qty or 0,
                             part_no=str(part or ""), description=str(desc or "")))
    return items


def write_sheet(template_path, out_path, rows: list[PricedRow], status: str) -> None:
    """Write a copy of the template with prices, ext, and audit columns filled."""
    wb = openpyxl.load_workbook(str(template_path))
    ws = wb.active
    for col, title in [(COL_STATUS, "Status"), (COL_SOURCE, "Source File"),
                       (COL_METHOD, "Match Method"), (COL_NOTES, "Notes/Review")]:
        ws.cell(row=HEADER_ROW, column=col, value=title)
    for row in rows:
        r = row.item.row
        ws.cell(row=r, column=COL_UNIT, value=row.unit_price)
        ws.cell(row=r, column=COL_EXT, value=row.ext_price)
        row_status = row.status if row.status != "PRICED" else status
        ws.cell(row=r, column=COL_STATUS, value=row_status)
        ws.cell(row=r, column=COL_SOURCE, value=", ".join(row.source_files))
        ws.cell(row=r, column=COL_METHOD, value=row.match_method)
        ws.cell(row=r, column=COL_NOTES, value=row.notes)
        if _needs_highlight(row):
            for col in range(COL_QTY, COL_NOTES + 1):
                ws.cell(row=r, column=col).fill = HIGHLIGHT
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))
