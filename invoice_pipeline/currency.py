from dataclasses import replace
from typing import Callable

from invoice_pipeline.models import Charges, ExtractedInvoice, LineItem

# Fixed known rates: USD per 1 unit of the foreign currency.
# 1 USD = 5.14 CNY  ->  1 CNY = 1/5.14 USD  (reproduces the SMS-0938 ball-valve $4.73).
KNOWN_RATES = {"CNY": 1 / 5.14}


def _default_rate(currency: str) -> float:
    cur = currency.upper()
    if cur in KNOWN_RATES:
        return KNOWN_RATES[cur]
    # Unknown currency: prompt (interactive runs only). Autonomous runs should
    # pass an explicit rate_provider or extend KNOWN_RATES so this never blocks.
    raw = input(f"Exchange rate to convert 1 {currency} -> USD: ").strip()
    return float(raw)


def to_usd(invoice: ExtractedInvoice,
           rate_provider: Callable[[str], float] = _default_rate) -> ExtractedInvoice:
    """Return a new invoice with all monetary fields converted to USD.

    USD invoices are returned unchanged. Non-monetary fields (qty, pack_size)
    are preserved. Known currencies (CNY) use the fixed KNOWN_RATES and never
    prompt, so autonomous runs do not block on input().
    """
    if invoice.currency.upper() == "USD":
        return invoice

    rate = rate_provider(invoice.currency)
    lines = [
        replace(li, unit_price=li.unit_price * rate, line_total=li.line_total * rate)
        for li in invoice.line_items
    ]
    ch = invoice.charges
    charges = Charges(shipping=ch.shipping * rate, tax=ch.tax * rate,
                      other=ch.other * rate, discount=ch.discount * rate)
    return replace(invoice, currency="USD", line_items=lines, charges=charges,
                   invoice_total=invoice.invoice_total * rate)
