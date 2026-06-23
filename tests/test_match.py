from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice, SMSItem
from invoice_pipeline.match import match_row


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


def test_no_match_returns_candidates_and_none_method():
    inv = _inv("ZZZ", "completely unrelated widget")
    item = SMSItem(1, 1, "ABC123", "garage door torsion spring hardware kit")
    m = match_row(item, [inv])
    assert m.method == "none"
    assert m.line is None
    assert len(m.candidates) >= 1
