from invoice_pipeline.models import ExtractedInvoice, LineItem, Contribution

MARKUP = 1.08


def contribution_for(invoice: ExtractedInvoice, line: LineItem) -> Contribution:
    """Build the loaded-cost contribution of one invoice line toward an SMS item.

    Charges are allocated to the line by its share of total invoice quantity.
    Pieces = invoice qty * pack_size (handles N-packs sold as one invoice unit).
    """
    total_qty = invoice.total_qty() or line.qty
    share = invoice.charges.total() * (line.qty / total_qty) if total_qty else 0.0
    return Contribution(
        line_total=line.line_total,
        charges_share=share,
        pieces=line.qty * line.pack_size,
        source_file=invoice.file,
        invoice_units=line.qty,
    )


def price_item(contributions: list[Contribution], markup: float = MARKUP) -> float:
    """Pooled unit price across all contributing invoices, rounded to cents."""
    total_pieces = sum(c.pieces for c in contributions)
    if total_pieces <= 0:
        raise ValueError("no pieces to price")
    total_loaded = sum(c.line_total + c.charges_share for c in contributions)
    return round(markup * total_loaded / total_pieces, 2)
