from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice, SMSItem
from invoice_pipeline.match import match_row, description_matches


def _inv(part, desc):
    return ExtractedInvoice("f.pdf", "v", "USD",
                            [LineItem(part, desc, 1, 10.0, 10.0)], Charges(), 10.0)


def test_exact_part_number_match():
    inv = _inv("XS508B1NAL2", "TELEMECANIQUE")
    item = SMSItem(1, 1, "XS508B1NAL2", "XS508B1NAL2 TELEMECANIQUE")
    m = match_row(item, [inv])
    assert m.method == "part"
    assert m.line.part_no == "XS508B1NAL2"


def test_part_contains_match_ignores_case_and_space():
    inv = _inv("100-NX209D10", "Allen Bradley contactor")
    item = SMSItem(1, 1, "100-nx209d10", "Allen Bradley 100-nx209d10 Contactor")
    m = match_row(item, [inv])
    assert m.method == "part"


def test_description_fallback_when_no_part_hit():
    inv = _inv("DTACKE-NOZZLE-70", "Copper Glue Gun Nozzle Assortment for Hot Melting Glue")
    item = SMSItem(1, 2, "boquillas", "Copper Glue Gun Nozzle Assortment for Hot Melting")
    m = match_row(item, [inv])
    assert m.method == "description"
    assert m.line is not None


def test_matches_via_alternate_part_number():
    # Invoice carries the manufacturer P/N as part_no but the buyer's item
    # number (matching the SMS part) as an alternate identifier.
    inv = ExtractedInvoice("f.pdf", "v", "USD",
                           [LineItem("1294C SL005-JVP", "CABLE,4C,SHLD,22AWG",
                                     2, 66.455, 132.91, alt_part_nos=["2356279"])],
                           Charges(), 132.91)
    item = SMSItem(1, 2, "2356279", "4-Conductor 22AWG Shielded Cable")
    m = match_row(item, [inv])
    assert m.method == "part"
    assert m.line.part_no == "1294C SL005-JVP"


def test_below_threshold_returns_closest_line_for_review():
    # Weak description overlap, different part numbers: not confident, but the
    # closest candidate line is still returned so the caller can patch + flag.
    inv = _inv("ZZZ", "completely unrelated widget")
    item = SMSItem(1, 1, "ABC123", "garage door torsion spring hardware kit")
    m = match_row(item, [inv])
    assert m.method == "low_confidence"
    assert m.line is not None
    assert m.score < 80.0
    assert len(m.candidates) >= 1


def test_description_matches_returns_every_confident_candidate():
    # Two invoices with the same description -> both are confident candidates,
    # so the caller can pick by quantity instead of always taking the first.
    a = ExtractedInvoice("a.pdf", "v", "USD",
                         [LineItem("VEND-A", "Adafruit Feather M0 WiFi", 1,
                                   39.95, 39.95)], Charges(), 39.95)
    b = ExtractedInvoice("b.pdf", "v", "USD",
                         [LineItem("VEND-B", "Adafruit Feather M0 WiFi", 3,
                                   39.95, 119.85)], Charges(), 119.85)
    item = SMSItem(1, 3, "SKU-X", "Adafruit Feather M0 WiFi")
    res = description_matches(item, [a, b])
    assert {inv.file for inv, _, _ in res} == {"a.pdf", "b.pdf"}


def test_no_candidate_lines_returns_none():
    # Truly nothing to patch with (no invoice lines at all).
    item = SMSItem(1, 1, "ABC123", "garage door torsion spring hardware kit")
    m = match_row(item, [])
    assert m.method == "none"
    assert m.line is None
