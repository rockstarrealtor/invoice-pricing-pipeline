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
