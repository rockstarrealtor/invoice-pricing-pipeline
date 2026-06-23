"""Invoice-grouped pricing with quantity-aware assignment.

The validated methodology prices per *invoice*, not per line:

    unit = (sum product line_totals + all charges) / total product pieces x 1.08

This handles two cases the simple per-line pricer misses:
  * one part split across multiple lines in a single invoice (pool the lines),
  * one SMS line supplied by multiple invoices (pool across invoices, e.g. a
    pack item bought twice and billed in two invoices).

Charge lines (freight, packaging, handling, tariff, tax) must already be folded
into `invoice.charges` by extraction, so `line_items` are products only.
"""
from dataclasses import dataclass, field

from invoice_pipeline.match import _norm
from invoice_pipeline.models import ExtractedInvoice, SMSItem

MARKUP = 1.08


@dataclass
class PartPricing:
    unit_price: float
    source_files: list[str] = field(default_factory=list)
    allocations: list[tuple] = field(default_factory=list)  # (invoice.file, units)
    audit: dict = field(default_factory=dict)


def _part_lines(inv: ExtractedInvoice, want: str):
    out = []
    for line in inv.line_items:
        lp = _norm(line.part_no)
        if lp and (lp == want or want in lp or lp in want):
            out.append(line)
    return out


def _group(inv: ExtractedInvoice, want: str) -> dict:
    lines = _part_lines(inv, want)
    pieces = sum(l.qty * l.pack_size for l in lines)
    base = sum(l.line_total for l in lines)
    part_qty = sum(l.qty for l in lines)
    total_qty = inv.total_qty() or part_qty
    charges_share = inv.charges.total() * (part_qty / total_qty) if total_qty else 0.0
    return {"inv": inv, "pieces": pieces, "base": base,
            "charges": charges_share, "units": part_qty}


def price_sms_item(item: SMSItem, invoices: list[ExtractedInvoice],
                   n_sms_lines_with_part: int):
    """Price an SMS row by part number, pooling/assigning invoices as needed.

    Returns a PartPricing, or None if the part matches no invoice line (caller
    should fall back to description matching).
    """
    want = _norm(item.part_no)
    if not want:
        return None
    groups = [_group(inv, want) for inv in invoices if _part_lines(inv, want)]
    if not groups:
        return None

    if n_sms_lines_with_part <= 1:
        chosen = groups                      # pool every invoice with this part
    else:
        # Multiple SMS rows share this part across multiple invoices: assign the
        # invoice whose product pieces is closest to this row's quantity.
        chosen = [min(groups, key=lambda g: abs(g["pieces"] - item.quantity))]

    pieces = sum(g["pieces"] for g in chosen)
    if pieces <= 0:
        return None
    base = sum(g["base"] for g in chosen)
    charges = sum(g["charges"] for g in chosen)
    unit = round(MARKUP * (base + charges) / pieces, 2)
    return PartPricing(
        unit_price=unit,
        source_files=[g["inv"].file for g in chosen],
        allocations=[(g["inv"].file, g["units"]) for g in chosen],
        audit={"base": round(base, 2), "charges": round(charges, 2),
               "pieces": pieces, "invoices": len(chosen)},
    )
