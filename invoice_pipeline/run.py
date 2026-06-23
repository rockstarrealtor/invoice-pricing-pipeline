import argparse
from dataclasses import dataclass, field
from pathlib import Path

from invoice_pipeline.ingest import ingest_folder
from invoice_pipeline.extract import extract_invoice
from invoice_pipeline.currency import to_usd
from invoice_pipeline.match import match_row
from invoice_pipeline.price import contribution_for, price_item
from invoice_pipeline.ledger import Ledger
from invoice_pipeline.finalize import finalize, PendingStore
from invoice_pipeline.writer import read_sms_items, write_sheet
from invoice_pipeline.models import PricedRow


@dataclass
class RunResult:
    status: str
    total: float
    output_files: list[str] = field(default_factory=list)
    needs_vision: list[str] = field(default_factory=list)


def run_pipeline(sms_path, inbox, processed_dir, ledger_path, pending_path, out_dir,
                 ingest_fn=ingest_folder, extract_fn=extract_invoice,
                 rate_provider=None):
    """Run one pass: read sheet, extract invoices, price rows, ledger, finalize."""
    docs = ingest_fn(inbox)
    needs_vision = [d.file for d in docs if d.kind == "needs_vision"]

    invoices = []
    non_usd_files: dict[str, str] = {}   # file -> original currency (e.g. CNY)
    for d in docs:
        if d.kind != "text":
            continue
        inv = extract_fn(d.file, d.text)
        if inv.currency.upper() != "USD":
            non_usd_files[inv.file] = inv.currency.upper()
        if rate_provider is not None:
            inv = to_usd(inv, rate_provider)
        else:
            inv = to_usd(inv)
        invoices.append(inv)

    ledger = Ledger(ledger_path)
    for idx, inv in enumerate(invoices):
        ledger.register(f"{Path(inv.file).name}:{idx}", inv.file, inv.total_qty())

    rows: list[PricedRow] = []
    for item in read_sms_items(sms_path):
        m = match_row(item, invoices)
        if m.method == "none":
            note = "no confident match; candidates: " + " | ".join(m.candidates)
            rows.append(PricedRow(item, None, None, "NEEDS REVIEW", "none",
                                  [], notes=note))
            continue
        contrib = contribution_for(m.invoice, m.line)
        unit = price_item([contrib])
        ext = round(unit * item.quantity, 2)
        idx = invoices.index(m.invoice)
        ledger.allocate(f"{Path(m.invoice.file).name}:{idx}", m.line.qty)
        cur = non_usd_files.get(m.invoice.file)
        status = "PRICED" if cur is None else "REVIEW (CNY)"
        note = "" if cur is None else f"converted from {cur} @ 1 USD = 5.14; verify manually"
        rows.append(PricedRow(item, unit, ext, status, m.method,
                              [m.invoice.file], notes=note,
                              audit={"base": m.line.unit_price,
                                     "charges": m.invoice.charges.total()}))

    store = PendingStore(pending_path)
    fin = finalize(rows, store)

    out_dir = Path(out_dir)
    output_files: list[str] = []
    for n, sheet_rows in enumerate(fin.sheets, start=1):
        suffix = "" if len(fin.sheets) == 1 else f"_part{n}"
        out = out_dir / f"{Path(sms_path).stem}{suffix}.xlsx"
        write_sheet(sms_path, out, sheet_rows, fin.status)
        output_files.append(str(out))

    ledger.move_consumed(processed_dir)
    ledger.save()

    return RunResult(status=fin.status, total=fin.total,
                     output_files=output_files, needs_vision=needs_vision)


def main():
    p = argparse.ArgumentParser(description="Invoice -> Excel pricing pipeline")
    p.add_argument("--sms", required=True, help="SMS sheet .xlsx (item list)")
    p.add_argument("--inbox", required=True, help="folder of source invoice PDFs")
    p.add_argument("--processed", default="processed")
    p.add_argument("--ledger", default="ledger.json")
    p.add_argument("--pending", default="pending.json")
    p.add_argument("--out", default="out")
    args = p.parse_args()
    res = run_pipeline(args.sms, args.inbox, args.processed, args.ledger,
                       args.pending, args.out)
    print(f"Status: {res.status}  Total: ${res.total:,.2f}")
    for f in res.output_files:
        print(f"  wrote {f}")
    for f in res.needs_vision:
        print(f"  NEEDS VISION (scanned, skipped): {f}")


if __name__ == "__main__":
    main()
