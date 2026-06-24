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


def test_parse_extraction_captures_alt_part_nos():
    payload = {
        "vendor": "Jameco", "currency": "USD",
        "line_items": [
            {"part_no": "1294C SL005-JVP", "description": "cable", "qty": 2,
             "unit_price": 66.455, "line_total": 132.91, "pack_size": 1,
             "alt_part_nos": ["2356279", "5724-CL-100"]},
        ],
        "charges": {"shipping": 14.79, "tax": 11.44, "other": 0.0, "discount": 0.0},
        "invoice_total": 159.14,
    }
    inv = parse_extraction("jameco.pdf", payload)
    assert inv.line_items[0].alt_part_nos == ["2356279", "5724-CL-100"]


def test_parse_extraction_defaults_alt_part_nos_to_empty():
    payload = {
        "vendor": "v", "currency": "USD",
        "line_items": [
            {"part_no": "X", "description": "d", "qty": 1, "unit_price": 1.0,
             "line_total": 1.0, "pack_size": 1},
        ],
        "charges": {"shipping": 0.0, "tax": 0.0, "other": 0.0, "discount": 0.0},
        "invoice_total": 1.0,
    }
    inv = parse_extraction("f.pdf", payload)
    assert inv.line_items[0].alt_part_nos == []


def test_schema_requires_line_items_and_charges():
    props = EXTRACTION_SCHEMA["properties"]
    assert "line_items" in props and "charges" in props and "currency" in props
    assert "alt_part_nos" in props["line_items"]["items"]["properties"]
