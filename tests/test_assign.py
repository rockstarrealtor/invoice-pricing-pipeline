from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice, SMSItem
from invoice_pipeline.assign import price_sms_item


def _inv(file, lines, charges=None):
    return ExtractedInvoice(file, "v", "USD", lines, charges or Charges(), 0.0)


def test_single_product_invoice_includes_all_charges():
    # DPA51CM44: base 372.40, tariff+ship 81.47, qty 4 -> 453.87/4*1.08 = 122.54
    inv = _inv("dk1.pdf",
               [LineItem("DPA51CM44", "relay", 4, 93.10, 372.40)],
               Charges(other=74.48, shipping=6.99))
    item = SMSItem(1, 4, "DPA51CM44", "RELAY MONITOR")
    p = price_sms_item(item, [inv], n_sms_lines_with_part=1)
    assert p.unit_price == 122.54
    assert p.allocations == [("dk1.pdf", 4)]


def test_part_split_across_two_lines_in_one_invoice_pools():
    # Bosch 36544680: 196.00(qty14) + 16.29(qty1) = 212.29 over 15 pcs -> 15.28
    inv = _inv("rad44680.pdf",
               [LineItem("3842168820", "switch bracket", 14, 14.0, 196.00),
                LineItem("3842168820", "switch bracket", 1, 16.29, 16.29)])
    item = SMSItem(1, 14, "3842168820", "SWITCH BRACKET")
    p = price_sms_item(item, [inv], n_sms_lines_with_part=2)
    assert p.unit_price == 15.28


def test_quantity_aware_assignment_between_two_invoices():
    # Same part in two invoices; SMS qty 2 must pick the 2-piece invoice (65.38),
    # not the 15-piece one.
    inv_big = _inv("rad44680.pdf",
                   [LineItem("3842168820", "bracket", 14, 14.0, 196.00),
                    LineItem("3842168820", "bracket", 1, 16.29, 16.29)])
    inv_small = _inv("rad33733.pdf",
                     [LineItem("3842168820", "bracket", 2, 16.29, 32.58)],
                     Charges(other=65.0, shipping=23.49))  # 50+15 incoming/handling + 23.49
    item2 = SMSItem(1, 2, "3842168820", "SWITCH BRACKET")
    p = price_sms_item(item2, [inv_big, inv_small], n_sms_lines_with_part=2)
    # (32.58 + 88.49)/2 * 1.08 = 65.38
    assert p.unit_price == 65.38
    assert p.source_files == ["rad33733.pdf"]


def test_cross_invoice_pooling_for_one_sms_line():
    # Ball valve (already converted to USD): two invoices pooled over 140 pcs.
    inv_a = _inv("cny_a.pdf",
                 [LineItem("1704A0014", "ball valve", 10, 39.49, 394.88, pack_size=10)],
                 Charges(tax=30.60))
    inv_b = _inv("cny_b.pdf",
                 [LineItem("1704A0014", "ball valve", 4, 43.60, 174.42, pack_size=10)],
                 Charges(tax=13.52))
    item = SMSItem(1, 140, "1704A0014", "ball valve")
    p = price_sms_item(item, [inv_a, inv_b], n_sms_lines_with_part=1)
    assert p.unit_price == 4.73
    assert set(f for f, _ in p.allocations) == {"cny_a.pdf", "cny_b.pdf"}


def test_matches_part_via_alternate_identifier():
    # Buyer item number 2356279 lives in alt_part_nos; price must still resolve.
    inv = _inv("jameco.pdf",
               [LineItem("1294C SL005-JVP", "cable", 2, 66.455, 132.91,
                         alt_part_nos=["2356279"])],
               Charges(shipping=14.79, tax=11.44))
    item = SMSItem(1, 2, "2356279", "4-Conductor cable")
    p = price_sms_item(item, [inv], n_sms_lines_with_part=1)
    assert p.unit_price == 85.94


def test_returns_none_when_no_part_match():
    inv = _inv("x.pdf", [LineItem("ZZZ", "unrelated", 1, 1.0, 1.0)])
    item = SMSItem(1, 1, "ABC", "something else")
    assert price_sms_item(item, [inv], 1) is None
