import openpyxl

from invoice_pipeline.models import SMSItem, PricedRow
from invoice_pipeline.writer import read_sms_items, write_sheet


def _make_sheet(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"])
    ws.append([10, "METALUX-LHBS-1330", "Metalux LHBS", None, None])
    ws.append([1, "XS508B1NAL2", "TELEMECANIQUE", None, None])
    wb.save(str(path))


def test_read_sms_items(tmp_path):
    p = tmp_path / "sms.xlsx"
    _make_sheet(p)
    items = read_sms_items(p)
    assert [i.part_no for i in items] == ["METALUX-LHBS-1330", "XS508B1NAL2"]
    assert items[0].quantity == 10


def test_write_sheet_fills_prices_and_status(tmp_path):
    p = tmp_path / "sms.xlsx"
    out = tmp_path / "out.xlsx"
    _make_sheet(p)
    items = read_sms_items(p)
    rows = [
        PricedRow(items[0], 102.69, 1026.90, "PRICED", "part", ["a.pdf"]),
        PricedRow(items[1], None, None, "NEEDS REVIEW", "none", [],
                  notes="no match; candidates: ..."),
    ]
    write_sheet(p, out, rows, status="READY TO SEND")
    wb = openpyxl.load_workbook(str(out))
    ws = wb.active
    assert ws.cell(row=2, column=4).value == 102.69     # Unit Price
    assert ws.cell(row=2, column=5).value == 1026.90    # Ext
    assert ws.cell(row=3, column=6).value == "NEEDS REVIEW"  # Status col added
    # priced row is not highlighted; review row is
    assert ws.cell(row=2, column=1).fill.fgColor.rgb in (None, "00000000")
    assert ws.cell(row=3, column=1).fill.fgColor.rgb.endswith("FFF2A8")
