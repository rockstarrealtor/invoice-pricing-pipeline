import argparse
from dataclasses import dataclass, field
from pathlib import Path

import re

from invoice_pipeline.ingest import ingest_folder
from invoice_pipeline.extract import extract_invoice
from invoice_pipeline.currency import to_usd
from invoice_pipeline.match import match_row, description_matches
from invoice_pipeline.assign import price_sms_item
from invoice_pipeline.price import contribution_for, price_item
from invoice_pipeline.ledger import Ledger
from invoice_pipeline.finalize import finalize, PendingStore
from invoice_pipeline.writer import read_sms_items, write_sheet
from invoice_pipeline.models import PricedRow


def _norm_part(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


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
    for inv in invoices:
        ledger.register(inv.file, inv.file, inv.total_qty())

    items = read_sms_items(sms_path)
    # How many SMS rows share each normalized part (drives invoice assignment).
    part_counts: dict[str, int] = {}
    for it in items:
        key = _norm_part(it.part_no)
        if key:
            part_counts[key] = part_counts.get(key, 0) + 1

    def _flag(files):
        cur = next((non_usd_files[f] for f in files if f in non_usd_files), None)
        if cur is None:
            return "PRICED", ""
        return "REVIEW (CNY)", f"converted from {cur} @ 1 USD = 5.14; verify manually"

    rows: list[PricedRow] = []
    for item in items:
        n = part_counts.get(_norm_part(item.part_no), 0)
        priced = price_sms_item(item, invoices, n) if n else None
        if priced is not None:
            ext = round(priced.unit_price * item.quantity, 2)
            for file, units in priced.allocations:
                ledger.allocate(file, units)
            status, note = _flag(priced.source_files)
            rows.append(PricedRow(item, priced.unit_price, ext, status, "part",
                                  priced.source_files, notes=note,
                                  audit=priced.audit))
            continue

        # Fallback A: confident description match(es), assigned quantity- and
        # consumption-aware. When several invoices share a description, pick the
        # one whose shipped quantity is closest to this row and still has units
        # left, then consume it -- so each invoice covers the units it actually
        # billed instead of one invoice's unit price being reused across rows.
        confident = description_matches(item, invoices)
        if confident:
            avail = [c for c in confident if ledger.remaining(c[0].file) > 0]
            pool = avail or confident
            inv_m, line_m, _ = min(
                pool, key=lambda c: abs(c[1].qty * c[1].pack_size - item.quantity))
            unit = price_item([contribution_for(inv_m, line_m)])
            ext = round(unit * item.quantity, 2)
            ledger.allocate(inv_m.file, line_m.qty)
            status, note = _flag([inv_m.file])
            if not avail:
                # No unconsumed invoice left to cover these units -> flag it.
                status = "REVIEW"
                note = ("matching invoices already consumed by other rows; "
                        "verify quantity coverage")
            rows.append(PricedRow(item, unit, ext, status, "description",
                                  [inv_m.file], notes=note,
                                  audit={"base": line_m.unit_price,
                                         "charges": inv_m.charges.total()}))
            continue

        # Fallback B: no confident match -> patch with the closest line + flag.
        m = match_row(item, invoices)
        if m.method == "none":
            note = "no candidate invoice line to patch from"
            rows.append(PricedRow(item, None, None, "NEEDS REVIEW", "none",
                                  [], notes=note))
            continue
        contrib = contribution_for(m.invoice, m.line)
        unit = price_item([contrib])
        ext = round(unit * item.quantity, 2)
        ledger.allocate(m.invoice.file, m.line.qty)
        status, note = _flag([m.invoice.file])
        if m.method == "low_confidence":
            # Patch with the closest value but flag it: highlighted for review.
            status = "REVIEW"
            note = (f"low-confidence match (score {m.score:.0f}); patched from "
                    f"closest line; verify. candidates: " + " | ".join(m.candidates))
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
