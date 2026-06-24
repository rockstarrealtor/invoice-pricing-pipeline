import os

import openpyxl

from invoice_pipeline.models import Charges, ExtractedInvoice, LineItem
from invoice_pipeline.run import run_pipeline


def _sheet(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"])
    ws.append([10, "METALUX-LHBS-1330", "Metalux LHBS", None, None])
    wb.save(str(path))


def test_end_to_end_prices_one_row(tmp_path, monkeypatch):
    sms = tmp_path / "SMS.xlsx"
    _sheet(sms)
    inbox = tmp_path / "current"
    inbox.mkdir()
    (inbox / "electric.pdf").write_text("placeholder")

    def fake_extract(file, text, client=None):
        return ExtractedInvoice(
            file, "Electric", "USD",
            [LineItem("METALUX-LHBS-1330", "Metalux LHBS", 10, 85.75, 857.50)],
            Charges(shipping=24.93, tax=68.39), 950.82)

    def fake_ingest(folder):
        from invoice_pipeline.ingest import SourceDoc
        return [SourceDoc(str(inbox / "electric.pdf"), "text", "irrelevant")]

    result = run_pipeline(
        sms_path=sms, inbox=inbox, processed_dir=tmp_path / "processed",
        ledger_path=tmp_path / "ledger.json", pending_path=tmp_path / "pending.json",
        out_dir=tmp_path / "out",
        ingest_fn=fake_ingest, extract_fn=fake_extract, rate_provider=lambda c: 1.0,
    )

    assert result.status == "PENDING"
    out_wb = openpyxl.load_workbook(str(result.output_files[0]))
    ws = out_wb.active
    assert ws.cell(row=2, column=4).value == 102.69
    assert (tmp_path / "processed" / "electric.pdf").exists()


def test_duplicate_description_rows_draw_from_distinct_invoices(tmp_path):
    # Two SMS rows for the same part that does NOT match any invoice part number
    # (so they fall to description matching), and two invoices with identical
    # descriptions but different quantities. Each row must draw from the invoice
    # whose shipped quantity matches it -- NOT both reuse the first invoice.
    sms = tmp_path / "SMS.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"])
    ws.append([1, "SKU-X", "Adafruit Feather M0 WiFi", None, None])
    ws.append([3, "SKU-X", "Adafruit Feather M0 WiFi", None, None])
    wb.save(str(sms))
    inbox = tmp_path / "current"
    inbox.mkdir()
    (inbox / "a.pdf").write_text("x")
    (inbox / "b.pdf").write_text("x")

    def fake_extract(file, text, client=None):
        if os.path.basename(file) == "a.pdf":   # qty 1, freight over 1 unit
            return ExtractedInvoice(file, "V", "USD",
                [LineItem("VEND-A", "Adafruit Feather M0 WiFi", 1, 39.95, 39.95)],
                Charges(shipping=8.49), 48.44)
        return ExtractedInvoice(file, "V", "USD",   # qty 3, freight over 3 units
            [LineItem("VEND-B", "Adafruit Feather M0 WiFi", 3, 39.95, 119.85)],
            Charges(shipping=9.39), 129.24)

    def fake_ingest(folder):
        from invoice_pipeline.ingest import SourceDoc
        return [SourceDoc(str(inbox / "a.pdf"), "text", "x"),
                SourceDoc(str(inbox / "b.pdf"), "text", "x")]

    result = run_pipeline(
        sms_path=sms, inbox=inbox, processed_dir=tmp_path / "processed",
        ledger_path=tmp_path / "ledger.json", pending_path=tmp_path / "pending.json",
        out_dir=tmp_path / "out",
        ingest_fn=fake_ingest, extract_fn=fake_extract, rate_provider=lambda c: 1.0,
    )

    ws = openpyxl.load_workbook(str(result.output_files[0])).active
    assert ws.cell(row=2, column=4).value == 52.32          # qty1 -> (39.95+8.49)*1.08
    assert "a.pdf" in ws.cell(row=2, column=7).value
    assert ws.cell(row=3, column=4).value == 46.53          # qty3 -> (119.85+9.39)*1.08/3
    assert "b.pdf" in ws.cell(row=3, column=7).value
    # Both invoices fully consumed -> both moved to processed (none left behind).
    assert (tmp_path / "processed" / "a.pdf").exists()
    assert (tmp_path / "processed" / "b.pdf").exists()


def test_low_confidence_row_is_patched_and_flagged(tmp_path):
    sms = tmp_path / "SMS.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"])
    ws.append([2, "INTERNAL-SKU-9", "4-Conductor 22AWG Shielded Cable", None, None])
    wb.save(str(sms))
    inbox = tmp_path / "current"
    inbox.mkdir()
    (inbox / "cable.pdf").write_text("placeholder")

    def fake_extract(file, text, client=None):
        # Different part number and terse description -> below fuzzy threshold.
        return ExtractedInvoice(
            file, "Jameco", "USD",
            [LineItem("1294C SL005", "CABLE,4C,22AWG,SHLD,PVC,UL2464,100FT", 2,
                      66.455, 132.91)],
            Charges(shipping=14.79, tax=11.44), 159.14)

    def fake_ingest(folder):
        from invoice_pipeline.ingest import SourceDoc
        return [SourceDoc(str(inbox / "cable.pdf"), "text", "irrelevant")]

    result = run_pipeline(
        sms_path=sms, inbox=inbox, processed_dir=tmp_path / "processed",
        ledger_path=tmp_path / "ledger.json", pending_path=tmp_path / "pending.json",
        out_dir=tmp_path / "out",
        ingest_fn=fake_ingest, extract_fn=fake_extract, rate_provider=lambda c: 1.0,
    )

    ws = openpyxl.load_workbook(str(result.output_files[0])).active
    assert ws.cell(row=2, column=4).value == 85.94      # closest value patched in
    assert ws.cell(row=2, column=6).value == "REVIEW"   # flagged, not blank
    assert ws.cell(row=2, column=1).fill.fgColor.rgb.endswith("FFF2A8")  # highlighted
