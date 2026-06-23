from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice
from invoice_pipeline.currency import to_usd


def _cny():
    return ExtractedInvoice("f.pdf", "T-Share", "CNY",
                            [LineItem("1704A0014", "ball valve", 10, 202.97, 2029.70, pack_size=10)],
                            Charges(tax=157.30), 2187.00)


def test_usd_invoice_is_unchanged():
    inv = ExtractedInvoice("f.pdf", "v", "USD",
                           [LineItem("P", "d", 1, 10.0, 10.0)], Charges(tax=1.0), 11.0)
    out = to_usd(inv, rate_provider=lambda cur: 99.0)
    assert out.currency == "USD"
    assert out.line_items[0].line_total == 10.0
    assert out.charges.tax == 1.0


def test_non_usd_is_converted_with_supplied_rate():
    out = to_usd(_cny(), rate_provider=lambda cur: 0.14)
    assert out.currency == "USD"
    assert round(out.line_items[0].line_total, 2) == round(2029.70 * 0.14, 2)
    assert round(out.line_items[0].unit_price, 2) == round(202.97 * 0.14, 2)
    assert round(out.charges.tax, 2) == round(157.30 * 0.14, 2)
    assert out.line_items[0].pack_size == 10  # non-monetary fields preserved


def test_default_rate_uses_known_cny_rate_without_prompting():
    from invoice_pipeline.currency import KNOWN_RATES
    assert round(KNOWN_RATES["CNY"], 5) == round(1 / 5.14, 5)
    out = to_usd(_cny())  # no rate_provider -> uses KNOWN_RATES, never calls input()
    assert out.currency == "USD"
    assert round(out.line_items[0].line_total, 2) == round(2029.70 / 5.14, 2)
