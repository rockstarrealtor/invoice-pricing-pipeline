from invoice_pipeline.extract import parse_extraction, EXTRACTION_SCHEMA


def test_parse_extraction_builds_invoice_from_json():
    payload = {
        "vendor": "Electric Bargin",
        "currency": "USD",
        "line_items": [
            {"part_no": "METALUX-LHBS-1330", "description": "Metalux LHBS",
             "qty": 10, "unit_price": 85.75, "line_total": 857.50, "pack_size": 1},
        ],
        "charges": {"shipping": 24.93, "tax": 68.39, "other": 0.0, "discount": 0.0},
        "invoice_total": 950.82,
    }
    inv = parse_extraction("electricbargin.pdf", payload)
    assert inv.file == "electricbargin.pdf"
    assert inv.currency == "USD"
    assert inv.line_items[0].part_no == "METALUX-LHBS-1330"
    assert inv.charges.tax == 68.39
    assert inv.total_qty() == 10


def test_schema_requires_line_items_and_charges():
    props = EXTRACTION_SCHEMA["properties"]
    assert "line_items" in props and "charges" in props and "currency" in props
