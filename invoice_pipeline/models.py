from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Charges:
    shipping: float = 0.0
    tax: float = 0.0
    other: float = 0.0
    discount: float = 0.0

    def total(self) -> float:
        return self.shipping + self.tax + self.other - self.discount


@dataclass
class LineItem:
    part_no: str
    description: str
    qty: float
    unit_price: float
    line_total: float
    pack_size: int = 1
    # Every OTHER identifier seen on this line (buyer/customer item number,
    # vendor SKU, catalog number, ...). Matching tries part_no and all of these.
    alt_part_nos: list[str] = field(default_factory=list)

    def part_keys(self) -> list[str]:
        """All identifiers for this line, primary first (raw, un-normalized)."""
        return [p for p in [self.part_no, *self.alt_part_nos] if p]


@dataclass
class ExtractedInvoice:
    file: str
    vendor: str
    currency: str
    line_items: list[LineItem]
    charges: Charges
    invoice_total: float

    def total_qty(self) -> float:
        return sum(li.qty for li in self.line_items)


@dataclass
class SMSItem:
    row: int
    quantity: float
    part_no: str
    description: str


@dataclass
class Contribution:
    """One source line's loaded cost toward a single SMS item."""
    line_total: float       # USD
    charges_share: float    # USD, charges allocated to this line
    pieces: float           # qty * pack_size
    source_file: str = ""
    invoice_units: float = 0.0   # invoice units consumed (qty), for the ledger


@dataclass
class PricedRow:
    item: SMSItem
    unit_price: Optional[float]
    ext_price: Optional[float]
    status: str                       # PRICED | REVIEW | NEEDS REVIEW
    match_method: str                 # part | description | low_confidence | none
    source_files: list[str] = field(default_factory=list)
    notes: str = ""
    audit: dict = field(default_factory=dict)
