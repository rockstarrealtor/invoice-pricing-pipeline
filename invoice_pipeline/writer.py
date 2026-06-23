from pathlib import Path

import openpyxl
from openpyxl.styles import PatternFill

from invoice_pipeline.models import SMSItem, PricedRow

# Column indices (1-based) for the standard SMS layout.
COL_QTY, COL_PART, COL_DESC, COL_UNIT, COL_EXT = 1, 2, 3, 4, 5
COL_STATUS, COL_SOURCE, COL_METHOD, COL_NOTES = 6, 7, 8, 9

HIGHLIGHT = PatternFill("solid", fgColor="FFF2A8")  # soft yellow for review rows


def _needs_highlight(row: PricedRow) -> bool:
    return row.status != "PRICED" or "CNY" in (row.notes or "")


def find_header_row(ws) -> int:
    """Locate the table header (a row with 'Quantity' and a 'Part' column).

    Sheets may carry an invoice header/metadata block above the line-item table;
    this skips it. Falls back to row 1 if no header row is found.
    """
    for r in range(1, min(ws.max_row, 60) + 1):
        cells = [str(ws.cell(row=r, column=c).value or "").strip().lower()
                 for c in range(1, 6)]
        if any(c == "quantity" for c in cells) and any("part" in c for c in cells):
            return r
    return 1


def _is_item_row(ws, r) -> bool:
    qty = ws.cell(row=r, column=COL_QTY).value
    part = ws.cell(row=r, column=COL_PART).value
    desc = ws.cell(row=r, column=COL_DESC).value
    if part or desc:
        return True
    return isinstance(qty, (int, float))


def read_sms_items(path) -> list[SMSItem]:
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb.active
    header = find_header_row(ws)
    items: list[SMSItem] = []
    for r in range(header + 1, ws.max_row + 1):
        if not _is_item_row(ws, r):
            continue
        qty = ws.cell(row=r, column=COL_QTY).value
        part = ws.cell(row=r, column=COL_PART).value
        desc = ws.cell(row=r, column=COL_DESC).value
        # skip total/footer rows that have no part and no numeric qty
        if not part and not desc:
            continue
        items.append(SMSItem(row=r, quantity=qty or 0,
                             part_no=str(part or ""), description=str(desc or "")))
    return items


def write_sheet(template_path, out_path, rows: list[PricedRow], status: str) -> None:
    """Write a copy of the template with prices, ext, and audit columns filled."""
    wb = openpyxl.load_workbook(str(template_path))
    ws = wb.active
    header_row = find_header_row(ws)
    for col, title in [(COL_STATUS, "Status"), (COL_SOURCE, "Source File"),
                       (COL_METHOD, "Match Method"), (COL_NOTES, "Notes/Review")]:
        ws.cell(row=header_row, column=col, value=title)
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
