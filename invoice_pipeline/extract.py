import json

from invoice_pipeline.models import Charges, ExtractedInvoice, LineItem

MODEL = "claude-sonnet-4-6"

EXTRACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "vendor": {"type": "string"},
        "currency": {"type": "string", "description": "ISO code, e.g. USD, CNY"},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "part_no": {"type": "string", "description": "the primary part number for the line"},
                    "alt_part_nos": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "EVERY other identifier shown for this line: buyer/customer item number, manufacturer P/N, vendor SKU, catalog/model number, UPC, etc. Empty list if there is only one identifier.",
                    },
                    "description": {"type": "string"},
                    "qty": {"type": "number"},
                    "unit_price": {"type": "number", "description": "price per invoice unit, in invoice currency"},
                    "line_total": {"type": "number", "description": "extended price for the line, in invoice currency"},
                    "pack_size": {"type": "integer", "description": "pieces per invoice unit; 1 unless the item is sold as an N-pack (e.g. '10PCS')"},
                },
                "required": ["part_no", "alt_part_nos", "description", "qty", "unit_price", "line_total", "pack_size"],
            },
        },
        "charges": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "shipping": {"type": "number"},
                "tax": {"type": "number"},
                "other": {"type": "number"},
                "discount": {"type": "number"},
            },
            "required": ["shipping", "tax", "other", "discount"],
        },
        "invoice_total": {"type": "number"},
    },
    "required": ["vendor", "currency", "line_items", "charges", "invoice_total"],
}

PROMPT = (
    "Extract the billing data from this vendor invoice text. Return every line "
    "item with its part number, description, quantity, per-unit price, and line "
    "total in the invoice's own currency. Capture EVERY identifier shown for a "
    "line: invoices often list several (a buyer/customer item number, the "
    "manufacturer P/N, a vendor SKU, a catalog or model number). Put one in "
    "part_no and ALL the others in alt_part_nos so the row can be matched on any "
    "of them; use an empty list only when there is genuinely just one. If an item "
    "is sold as an N-piece pack (e.g. '10PCS ...'), set pack_size to N; otherwise "
    "1. Put shipping, tax, any other fees, and discounts into charges (0 if "
    "absent). Do not convert currency and do not compute markups.\n\n"
    "INVOICE TEXT:\n"
)


def parse_extraction(file: str, payload: dict) -> ExtractedInvoice:
    """Turn the validated JSON payload into an ExtractedInvoice."""
    lines = [
        LineItem(
            part_no=li["part_no"], description=li["description"], qty=li["qty"],
            unit_price=li["unit_price"], line_total=li["line_total"],
            pack_size=li.get("pack_size", 1),
            alt_part_nos=li.get("alt_part_nos", []),
        )
        for li in payload["line_items"]
    ]
    c = payload["charges"]
    charges = Charges(shipping=c["shipping"], tax=c["tax"],
                      other=c["other"], discount=c["discount"])
    return ExtractedInvoice(
        file=file, vendor=payload["vendor"], currency=payload["currency"],
        line_items=lines, charges=charges, invoice_total=payload["invoice_total"],
    )


def extract_invoice(file: str, text: str, client=None) -> ExtractedInvoice:
    """Call Claude to extract structured invoice data from PDF text.

    `client` defaults to a fresh anthropic.Anthropic(); inject a fake in tests.
    Only used for the headless (API-key) deployment; the Claude Code workflow
    supplies extractions directly via parse_extraction.
    """
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        output_config={"format": {"type": "json_schema", "schema": EXTRACTION_SCHEMA}},
        messages=[{"role": "user", "content": PROMPT + text}],
    )
    payload = json.loads(next(b.text for b in resp.content if b.type == "text"))
    return parse_extraction(file, payload)
