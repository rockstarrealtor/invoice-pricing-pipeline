from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice


def test_charges_total_subtracts_discount():
    c = Charges(shipping=10.0, tax=5.0, other=1.0, discount=2.0)
    assert c.total() == 14.0


def test_invoice_total_qty_sums_line_quantities():
    inv = ExtractedInvoice(
        file="a.pdf", vendor="Acme", currency="USD",
        line_items=[
            LineItem("P1", "thing one", qty=2, unit_price=5.0, line_total=10.0),
            LineItem("P2", "thing two", qty=3, unit_price=4.0, line_total=12.0),
        ],
        charges=Charges(), invoice_total=22.0,
    )
    assert inv.total_qty() == 5
