from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice, Contribution
from invoice_pipeline.price import contribution_for, price_item


def _inv(currency, lines, charges):
    return ExtractedInvoice("f.pdf", "v", currency, lines, charges, 0.0)


def test_electricbargin_single_line_with_tax_and_shipping():
    inv = _inv("USD",
               [LineItem("METALUX-LHBS-1330", "Metalux LHBS", qty=10,
                         unit_price=85.75, line_total=857.50)],
               Charges(shipping=24.93, tax=68.39))
    c = contribution_for(inv, inv.line_items[0])
    assert price_item([c]) == 102.69


def test_multi_item_invoice_allocates_charges_by_qty_share():
    inv = _inv("USD",
               [LineItem("150102", "Wera screwdriver", qty=1,
                         unit_price=122.87, line_total=122.87),
                LineItem("OTHER", "other item", qty=1,
                         unit_price=100.0, line_total=100.0)],
               Charges(tax=19.04))
    c = contribution_for(inv, inv.line_items[0])
    assert price_item([c]) == 142.98


def test_pooling_packs_across_two_invoices():
    inv_a = _inv("USD",
                 [LineItem("1704A0014", "ball valve", qty=10,
                           unit_price=202.97, line_total=2029.70, pack_size=10)],
                 Charges(tax=157.30))
    inv_b = _inv("USD",
                 [LineItem("1704A0014", "ball valve", qty=4,
                           unit_price=224.13, line_total=896.54, pack_size=10)],
                 Charges(tax=69.48))
    ca = contribution_for(inv_a, inv_a.line_items[0])
    cb = contribution_for(inv_b, inv_b.line_items[0])
    assert price_item([ca, cb]) == 24.32


def test_no_pieces_raises():
    import pytest
    with pytest.raises(ValueError):
        price_item([])
