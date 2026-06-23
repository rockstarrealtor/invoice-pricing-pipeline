# Invoice → Excel Pricing Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fill unit/ext prices on an SMS invoice sheet by reading the cost basis from heterogeneous vendor PDFs (LLM extraction), applying the validated `(base + charges/qty) × 1.08` formula, and managing the ledger / $2k–$5k / move-to-processed accounting around it.

**Architecture:** A Python package `invoice_pipeline` of single-responsibility modules. The LLM (Claude API) only *extracts* structured fields from each PDF; all arithmetic, matching, thresholds, and state are deterministic Python. State lives in `ledger.json` and `pending.json`; fully-consumed invoices move to `processed/`.

**Tech Stack:** Python 3.11+, PyMuPDF (PDF text), `anthropic` SDK (Claude Sonnet 4.6, structured outputs), rapidfuzz (fuzzy match), openpyxl (Excel), pytest.

**Acceptance criteria:** Running the pipeline on `Data/SMS-0938-invoice` must reproduce the unit prices on the original **`SMS-0938.pdf`** exactly (the hand-built ground truth). The fixed exchange rate is **1 USD = 5.14 CNY** (i.e. multiply CNY by `1/5.14`), which reproduces the CNY ball-valve at $4.73. If, after a run, the **only** remaining discrepancies are CNY-sourced products, the pipeline must **highlight those rows** (yellow fill + `REVIEW (CNY)` status) for manual intervention rather than fail. Any non-CNY discrepancy is a real bug to fix.

---

## File Structure

```
invoice_pipeline/
  __init__.py
  models.py        # dataclasses: Charges, LineItem, ExtractedInvoice, SMSItem, Contribution, PricedRow
  ingest.py        # scan folder, extract PDF text, classify text/needs_vision
  extract.py       # Claude call w/ strict JSON schema -> ExtractedInvoice
  currency.py      # convert non-USD line/charge amounts to USD (prompt for rate)
  match.py         # match an SMSItem to source invoice line(s): part-no then fuzzy desc
  price.py         # the formula: charge allocation, pack-size, multi-invoice pooling, 8% markup
  ledger.py        # ledger.json: register/allocate units, fully-consumed -> move to processed/
  finalize.py      # totals, $2k PENDING + pending.json carry-over, $5k two-way split
  writer.py        # openpyxl: fill Unit Price + Ext + Status/Source/Match/Notes columns
  run.py           # CLI orchestrator for one pass
tests/
  conftest.py
  fixtures/invoices/   # sample ExtractedInvoice JSON for mocked tests
  test_models.py
  test_price.py
  test_match.py
  test_currency.py
  test_ledger.py
  test_finalize.py
  test_extract.py
  test_writer.py
pyproject.toml
README.md
```

---

## Task 0: Project setup

**Files:**
- Create: `pyproject.toml`, `invoice_pipeline/__init__.py`, `tests/conftest.py`, `.gitignore`

- [ ] **Step 1: Initialize git and virtualenv**

Run:
```bash
cd /Users/yogi/code/automations/javier
git init
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

- [ ] **Step 2: Create `pyproject.toml`**

```toml
[project]
name = "invoice-pipeline"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "pymupdf>=1.24",
    "anthropic>=0.40",
    "rapidfuzz>=3.9",
    "openpyxl>=3.1",
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[tool.pytest.ini_options]
testpaths = ["tests"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"
```

- [ ] **Step 3: Create `.gitignore`**

```gitignore
.venv/
__pycache__/
*.pyc
processed/
ledger.json
pending.json
~$*.xlsx
.DS_Store
```

- [ ] **Step 4: Create package + test scaffolding**

`invoice_pipeline/__init__.py`:
```python
"""Invoice -> Excel pricing pipeline."""
```

`tests/conftest.py`:
```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
```

- [ ] **Step 5: Install and verify**

Run:
```bash
python -m pip install -e ".[dev]"
pytest -q
```
Expected: `no tests ran` (exit 5) — scaffolding imports cleanly.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml .gitignore invoice_pipeline/__init__.py tests/conftest.py
git commit -m "chore: project scaffold for invoice pricing pipeline"
```

---

## Task 1: Data models

**Files:**
- Create: `invoice_pipeline/models.py`
- Test: `tests/test_models.py`

- [ ] **Step 1: Write the failing test**

`tests/test_models.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.models'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/models.py`:
```python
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
    status: str                       # PRICED | NEEDS REVIEW
    match_method: str                 # part | description | none
    source_files: list[str] = field(default_factory=list)
    notes: str = ""
    audit: dict = field(default_factory=dict)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_models.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/models.py tests/test_models.py
git commit -m "feat: core dataclasses for invoice pipeline"
```

---

## Task 2: Pricing engine

**Files:**
- Create: `invoice_pipeline/price.py`
- Test: `tests/test_price.py`

- [ ] **Step 1: Write the failing test (uses validated ground-truth values)**

`tests/test_price.py`:
```python
from invoice_pipeline.models import Charges, LineItem, ExtractedInvoice, Contribution
from invoice_pipeline.price import contribution_for, price_item


def _inv(currency, lines, charges):
    return ExtractedInvoice("f.pdf", "v", currency, lines, charges, 0.0)


def test_electricbargin_single_line_with_tax_and_shipping():
    inv = _inv("USD",
               [LineItem("METALUX-LHBS-1330", "Metalux LHBS", qty=10,
                         unit_price=85.75, line_total=857.50)],
               Charges(shipping=24.93, tax=68.39))
    c = contribution_for(inv, inv.line_items[0])
    assert price_item([c]) == 102.69


def test_multi_item_invoice_allocates_charges_by_qty_share():
    # Wera line shares a 19.04 tax with one other qty-1 item -> share 9.52
    inv = _inv("USD",
               [LineItem("150102", "Wera screwdriver", qty=1,
                         unit_price=122.87, line_total=122.87),
                LineItem("OTHER", "other item", qty=1,
                         unit_price=100.0, line_total=100.0)],
               Charges(tax=19.04))
    c = contribution_for(inv, inv.line_items[0])
    assert price_item([c]) == 142.98


def test_pooling_packs_across_two_invoices():
    # Ball valve: 10 packs + 4 packs, pack_size 10 -> 140 pieces, pooled (USD figures)
    inv_a = _inv("USD",
                 [LineItem("1704A0014", "ball valve", qty=10,
                           unit_price=202.97, line_total=2029.70, pack_size=10)],
                 Charges(tax=157.30))
    inv_b = _inv("USD",
                 [LineItem("1704A0014", "ball valve", qty=4,
                           unit_price=224.13, line_total=896.54, pack_size=10)],
                 Charges(tax=69.48))
    ca = contribution_for(inv_a, inv_a.line_items[0])
    cb = contribution_for(inv_b, inv_b.line_items[0])
    # (2187.00 + 966.02) / 140 * 1.08
    assert price_item([ca, cb]) == 24.32


def test_no_pieces_raises():
    import pytest
    with pytest.raises(ValueError):
        price_item([])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_price.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.price'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/price.py`:
```python
from invoice_pipeline.models import ExtractedInvoice, LineItem, Contribution

MARKUP = 1.08


def contribution_for(invoice: ExtractedInvoice, line: LineItem) -> Contribution:
    """Build the loaded-cost contribution of one invoice line toward an SMS item.

    Charges are allocated to the line by its share of total invoice quantity.
    Pieces = invoice qty * pack_size (handles N-packs sold as one invoice unit).
    """
    total_qty = invoice.total_qty() or line.qty
    share = invoice.charges.total() * (line.qty / total_qty) if total_qty else 0.0
    return Contribution(
        line_total=line.line_total,
        charges_share=share,
        pieces=line.qty * line.pack_size,
        source_file=invoice.file,
        invoice_units=line.qty,
    )


def price_item(contributions: list[Contribution], markup: float = MARKUP) -> float:
    """Pooled unit price across all contributing invoices, rounded to cents."""
    total_pieces = sum(c.pieces for c in contributions)
    if total_pieces <= 0:
        raise ValueError("no pieces to price")
    total_loaded = sum(c.line_total + c.charges_share for c in contributions)
    return round(markup * total_loaded / total_pieces, 2)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_price.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/price.py tests/test_price.py
git commit -m "feat: pricing engine with charge allocation, pack-size, pooling"
```

---

## Task 3: Matching engine

**Files:**
- Create: `invoice_pipeline/match.py`
- Test: `tests/test_match.py`

- [ ] **Step 1: Write the failing test**

`tests/test_match.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_match.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.match'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/match.py`:
```python
import re
from dataclasses import dataclass, field
from typing import Optional

from rapidfuzz import fuzz

from invoice_pipeline.models import ExtractedInvoice, LineItem, SMSItem

DESC_THRESHOLD = 80.0   # rapidfuzz token_set_ratio score required for a desc match


@dataclass
class MatchResult:
    method: str                       # part | description | none
    invoice: Optional[ExtractedInvoice] = None
    line: Optional[LineItem] = None
    score: float = 0.0
    candidates: list[str] = field(default_factory=list)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def match_row(item: SMSItem, invoices: list[ExtractedInvoice]) -> MatchResult:
    """Match an SMS row to a source invoice line.

    1. Part No: normalized equality, or either string contained in the other.
    2. Fallback: fuzzy description (token_set_ratio) above DESC_THRESHOLD.
    3. Otherwise: method='none' with the best few candidate descriptions.
    """
    want_part = _norm(item.part_no)
    if want_part:
        for inv in invoices:
            for line in inv.line_items:
                lp = _norm(line.part_no)
                if lp and (lp == want_part or want_part in lp or lp in want_part):
                    return MatchResult("part", inv, line, 100.0)

    best = MatchResult("none", score=0.0)
    scored: list[tuple[float, str]] = []
    for inv in invoices:
        for line in inv.line_items:
            score = fuzz.token_set_ratio(item.description, line.description)
            scored.append((score, line.description))
            if score > best.score:
                best = MatchResult("description", inv, line, score)

    if best.score >= DESC_THRESHOLD:
        return best

    scored.sort(reverse=True)
    return MatchResult("none", candidates=[d for _, d in scored[:3]])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_match.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/match.py tests/test_match.py
git commit -m "feat: part-number + fuzzy-description matching"
```

---

## Task 4: Currency conversion

**Files:**
- Create: `invoice_pipeline/currency.py`
- Test: `tests/test_currency.py`

- [ ] **Step 1: Write the failing test**

`tests/test_currency.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_currency.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.currency'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/currency.py`:
```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_currency.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/currency.py tests/test_currency.py
git commit -m "feat: non-USD currency conversion with rate provider"
```

---

## Task 5: Unit ledger + move-to-processed

**Files:**
- Create: `invoice_pipeline/ledger.py`
- Test: `tests/test_ledger.py`

- [ ] **Step 1: Write the failing test**

`tests/test_ledger.py`:
```python
import json
from pathlib import Path

from invoice_pipeline.ledger import Ledger


def test_register_then_allocate_decrements(tmp_path):
    led = Ledger(tmp_path / "ledger.json")
    led.register("inv-1", "inv1.pdf", total_units=10)
    led.allocate("inv-1", 6)
    assert led.remaining("inv-1") == 4
    assert "inv-1" not in led.fully_consumed_ids()


def test_full_allocation_marks_consumed(tmp_path):
    led = Ledger(tmp_path / "ledger.json")
    led.register("inv-1", "inv1.pdf", total_units=10)
    led.allocate("inv-1", 10)
    assert led.remaining("inv-1") == 0
    assert "inv-1" in led.fully_consumed_ids()


def test_save_and_reload_roundtrips(tmp_path):
    path = tmp_path / "ledger.json"
    led = Ledger(path)
    led.register("inv-1", "inv1.pdf", total_units=5)
    led.allocate("inv-1", 2)
    led.save()
    again = Ledger(path)
    assert again.remaining("inv-1") == 3


def test_move_processed_moves_only_consumed(tmp_path):
    src = tmp_path / "current"
    dst = tmp_path / "processed"
    src.mkdir()
    (src / "inv1.pdf").write_text("a")
    (src / "inv2.pdf").write_text("b")
    led = Ledger(tmp_path / "ledger.json")
    led.register("inv-1", str(src / "inv1.pdf"), total_units=4)
    led.register("inv-2", str(src / "inv2.pdf"), total_units=4)
    led.allocate("inv-1", 4)  # fully consumed
    led.allocate("inv-2", 1)  # partial
    moved = led.move_consumed(dst)
    assert moved == [str(dst / "inv1.pdf")]
    assert (dst / "inv1.pdf").exists()
    assert (src / "inv2.pdf").exists()        # partial stays
    assert not (src / "inv1.pdf").exists()    # consumed removed from current
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ledger.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.ledger'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/ledger.py`:
```python
import json
import shutil
from pathlib import Path


class Ledger:
    """Per-invoice unit accounting persisted to a JSON file.

    Records total/remaining units per source invoice. When an invoice's
    remaining units reach zero it is 'fully consumed' and its file may be
    moved out of the current folder into processed/.
    """

    def __init__(self, path):
        self.path = Path(path)
        self._data = {"invoices": {}}
        if self.path.exists():
            self._data = json.loads(self.path.read_text())

    def register(self, invoice_id: str, file: str, total_units: float) -> None:
        inv = self._data["invoices"].get(invoice_id)
        if inv is None:
            self._data["invoices"][invoice_id] = {
                "file": file, "total_units": total_units, "remaining_units": total_units,
            }

    def allocate(self, invoice_id: str, units: float) -> float:
        inv = self._data["invoices"][invoice_id]
        inv["remaining_units"] = max(0.0, inv["remaining_units"] - units)
        return inv["remaining_units"]

    def remaining(self, invoice_id: str) -> float:
        return self._data["invoices"][invoice_id]["remaining_units"]

    def fully_consumed_ids(self) -> list[str]:
        return [iid for iid, inv in self._data["invoices"].items()
                if inv["remaining_units"] <= 0]

    def move_consumed(self, processed_dir) -> list[str]:
        """Move every fully-consumed invoice file into processed_dir.

        Returns the list of destination paths. Files already gone are skipped.
        """
        dst_dir = Path(processed_dir)
        dst_dir.mkdir(parents=True, exist_ok=True)
        moved: list[str] = []
        for iid in self.fully_consumed_ids():
            src = Path(self._data["invoices"][iid]["file"])
            if not src.exists():
                continue
            dest = dst_dir / src.name
            shutil.move(str(src), str(dest))
            self._data["invoices"][iid]["file"] = str(dest)
            moved.append(str(dest))
        return moved

    def save(self) -> None:
        self.path.write_text(json.dumps(self._data, indent=2))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ledger.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/ledger.py tests/test_ledger.py
git commit -m "feat: unit ledger with move-to-processed on full consumption"
```

---

## Task 6: Finalize — thresholds, carry-over, split

**Files:**
- Create: `invoice_pipeline/finalize.py`
- Test: `tests/test_finalize.py`

- [ ] **Step 1: Write the failing test**

`tests/test_finalize.py`:
```python
from invoice_pipeline.models import SMSItem, PricedRow
from invoice_pipeline.finalize import finalize, PendingStore


def _row(ext):
    item = SMSItem(1, 1, "P", "d")
    return PricedRow(item, unit_price=ext, ext_price=ext, status="PRICED",
                     match_method="part", source_files=["f.pdf"])


def test_below_2k_is_pending(tmp_path):
    store = PendingStore(tmp_path / "pending.json")
    result = finalize([_row(500.0), _row(400.0)], store)
    assert result.status == "PENDING"
    assert len(result.sheets) == 1
    assert store.load_rows()  # rows were stashed for carry-over


def test_carryover_merges_into_next_run(tmp_path):
    store = PendingStore(tmp_path / "pending.json")
    finalize([_row(900.0)], store)                 # 900 -> PENDING, stashed
    result = finalize([_row(1500.0)], store)       # 900 + 1500 = 2400 -> READY
    assert result.status == "READY TO SEND"
    assert round(result.total, 2) == 2400.0
    assert store.load_rows() == []                 # carry-over cleared on finalize


def test_over_5k_splits_into_two_halves(tmp_path):
    store = PendingStore(tmp_path / "pending.json")
    rows = [_row(2000.0), _row(2000.0), _row(2000.0)]  # 6000
    result = finalize(rows, store)
    assert result.status == "READY TO SEND"
    assert len(result.sheets) == 2
    assert len(result.sheets[0]) + len(result.sheets[1]) == 3


def test_between_2k_and_5k_is_single_ready_sheet(tmp_path):
    store = PendingStore(tmp_path / "pending.json")
    result = finalize([_row(3000.0)], store)
    assert result.status == "READY TO SEND"
    assert len(result.sheets) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_finalize.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.finalize'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/finalize.py`:
```python
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

from invoice_pipeline.models import SMSItem, PricedRow

SEND_THRESHOLD = 2000.0
SPLIT_THRESHOLD = 5000.0


@dataclass
class FinalizeResult:
    status: str                    # PENDING | READY TO SEND
    total: float
    sheets: list[list[PricedRow]] = field(default_factory=list)


class PendingStore:
    """Persists sub-$2k rows across runs/days until the total clears $2k."""

    def __init__(self, path):
        self.path = Path(path)

    def load_rows(self) -> list[PricedRow]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text())
        rows = []
        for r in raw:
            item = SMSItem(**r["item"])
            rows.append(PricedRow(
                item=item, unit_price=r["unit_price"], ext_price=r["ext_price"],
                status=r["status"], match_method=r["match_method"],
                source_files=r["source_files"], notes=r.get("notes", ""),
                audit=r.get("audit", {}),
            ))
        return rows

    def save_rows(self, rows: list[PricedRow]) -> None:
        self.path.write_text(json.dumps([
            {
                "item": asdict(r.item), "unit_price": r.unit_price,
                "ext_price": r.ext_price, "status": r.status,
                "match_method": r.match_method, "source_files": r.source_files,
                "notes": r.notes, "audit": r.audit,
            } for r in rows
        ], indent=2))

    def clear(self) -> None:
        if self.path.exists():
            self.path.unlink()


def _priced_total(rows: list[PricedRow]) -> float:
    return round(sum(r.ext_price or 0.0 for r in rows), 2)


def _split_two(rows: list[PricedRow]) -> list[list[PricedRow]]:
    mid = (len(rows) + 1) // 2
    return [rows[:mid], rows[mid:]]


def finalize(new_rows: list[PricedRow], store: PendingStore) -> FinalizeResult:
    """Merge carry-over, total, and apply the $2k hold / $5k split rules."""
    rows = store.load_rows() + new_rows
    total = _priced_total(rows)

    if total <= SEND_THRESHOLD:
        store.save_rows(rows)
        return FinalizeResult(status="PENDING", total=total, sheets=[rows])

    store.clear()
    if total > SPLIT_THRESHOLD:
        return FinalizeResult(status="READY TO SEND", total=total,
                              sheets=_split_two(rows))
    return FinalizeResult(status="READY TO SEND", total=total, sheets=[rows])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_finalize.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/finalize.py tests/test_finalize.py
git commit -m "feat: finalize with 2k hold, cross-run carry-over, 5k two-way split"
```

---

## Task 7: PDF ingest

**Files:**
- Create: `invoice_pipeline/ingest.py`
- Test: `tests/test_ingest.py`

- [ ] **Step 1: Write the failing test**

`tests/test_ingest.py`:
```python
import fitz  # PyMuPDF

from invoice_pipeline.ingest import ingest_folder


def _make_pdf(path, text):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()


def test_text_pdf_is_classified_text_with_extracted_content(tmp_path):
    _make_pdf(tmp_path / "a.pdf", "Invoice total 123.45")
    docs = ingest_folder(tmp_path)
    assert len(docs) == 1
    assert docs[0].kind == "text"
    assert "123.45" in docs[0].text
    assert docs[0].file.endswith("a.pdf")


def test_empty_pdf_is_flagged_needs_vision(tmp_path):
    _make_pdf(tmp_path / "blank.pdf", "   ")
    docs = ingest_folder(tmp_path)
    assert docs[0].kind == "needs_vision"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ingest.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.ingest'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/ingest.py`:
```python
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

MIN_TEXT_CHARS = 20


@dataclass
class SourceDoc:
    file: str
    kind: str   # text | needs_vision
    text: str = ""


def ingest_folder(folder) -> list[SourceDoc]:
    """Extract text from every PDF in folder (non-recursive).

    Files whose extracted text is shorter than MIN_TEXT_CHARS are flagged
    'needs_vision' (likely scanned) and not given text content.
    """
    docs: list[SourceDoc] = []
    for path in sorted(Path(folder).glob("*.pdf")) + sorted(Path(folder).glob("*.PDF")):
        with fitz.open(str(path)) as doc:
            text = "\n".join(page.get_text() for page in doc)
        if len(text.strip()) >= MIN_TEXT_CHARS:
            docs.append(SourceDoc(str(path), "text", text))
        else:
            docs.append(SourceDoc(str(path), "needs_vision"))
    return docs
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_ingest.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/ingest.py tests/test_ingest.py
git commit -m "feat: PDF text ingest with scanned-file flagging"
```

---

## Task 8: LLM extraction (Claude, structured output)

**Files:**
- Create: `invoice_pipeline/extract.py`
- Test: `tests/test_extract.py`

- [ ] **Step 1: Write the failing test (LLM client is injected + mocked)**

`tests/test_extract.py`:
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_extract.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.extract'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/extract.py`:
```python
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
                    "part_no": {"type": "string"},
                    "description": {"type": "string"},
                    "qty": {"type": "number"},
                    "unit_price": {"type": "number", "description": "price per invoice unit, in invoice currency"},
                    "line_total": {"type": "number", "description": "extended price for the line, in invoice currency"},
                    "pack_size": {"type": "integer", "description": "pieces per invoice unit; 1 unless the item is sold as an N-pack (e.g. '10PCS')"},
                },
                "required": ["part_no", "description", "qty", "unit_price", "line_total", "pack_size"],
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
    "total in the invoice's own currency. If an item is sold as an N-piece pack "
    "(e.g. '10PCS ...'), set pack_size to N; otherwise 1. Put shipping, tax, any "
    "other fees, and discounts into charges (0 if absent). Do not convert "
    "currency and do not compute markups.\n\nINVOICE TEXT:\n"
)


def parse_extraction(file: str, payload: dict) -> ExtractedInvoice:
    """Turn the validated JSON payload into an ExtractedInvoice."""
    lines = [
        LineItem(
            part_no=li["part_no"], description=li["description"], qty=li["qty"],
            unit_price=li["unit_price"], line_total=li["line_total"],
            pack_size=li.get("pack_size", 1),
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_extract.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/extract.py tests/test_extract.py
git commit -m "feat: Claude structured-output extraction of invoice fields"
```

---

## Task 9: Excel reader + writer

**Files:**
- Create: `invoice_pipeline/writer.py`
- Test: `tests/test_writer.py`

- [ ] **Step 1: Write the failing test**

`tests/test_writer.py`:
```python
import openpyxl

from invoice_pipeline.models import SMSItem, PricedRow
from invoice_pipeline.writer import read_sms_items, write_sheet


def _make_sheet(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"])
    ws.append([10, "METALUX-LHBS-1330", "Metalux LHBS", None, None])
    ws.append([1, "XS508B1NAL2", "TELEMECANIQUE", None, None])
    wb.save(str(path))


def test_read_sms_items(tmp_path):
    p = tmp_path / "sms.xlsx"
    _make_sheet(p)
    items = read_sms_items(p)
    assert [i.part_no for i in items] == ["METALUX-LHBS-1330", "XS508B1NAL2"]
    assert items[0].quantity == 10


def test_write_sheet_fills_prices_and_status(tmp_path):
    p = tmp_path / "sms.xlsx"
    out = tmp_path / "out.xlsx"
    _make_sheet(p)
    items = read_sms_items(p)
    rows = [
        PricedRow(items[0], 102.69, 1026.90, "PRICED", "part", ["a.pdf"]),
        PricedRow(items[1], None, None, "NEEDS REVIEW", "none", [],
                  notes="no match; candidates: ..."),
    ]
    write_sheet(p, out, rows, status="READY TO SEND")
    wb = openpyxl.load_workbook(str(out))
    ws = wb.active
    assert ws.cell(row=2, column=4).value == 102.69     # Unit Price
    assert ws.cell(row=2, column=5).value == 1026.90    # Ext
    assert ws.cell(row=3, column=6).value == "NEEDS REVIEW"  # Status col added
    # priced row is not highlighted; review row is
    assert ws.cell(row=2, column=1).fill.fgColor.rgb in (None, "00000000")
    assert ws.cell(row=3, column=1).fill.fgColor.rgb.endswith("FFF2A8")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_writer.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.writer'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/writer.py`:
```python
from pathlib import Path

import openpyxl
from openpyxl.styles import PatternFill

from invoice_pipeline.models import SMSItem, PricedRow

# Column indices (1-based) for the standard SMS layout.
COL_QTY, COL_PART, COL_DESC, COL_UNIT, COL_EXT = 1, 2, 3, 4, 5
COL_STATUS, COL_SOURCE, COL_METHOD, COL_NOTES = 6, 7, 8, 9
HEADER_ROW = 1

HIGHLIGHT = PatternFill("solid", fgColor="FFF2A8")  # soft yellow for review rows


def _needs_highlight(row: PricedRow) -> bool:
    return row.status != "PRICED" or "CNY" in (row.notes or "")


def read_sms_items(path) -> list[SMSItem]:
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb.active
    items: list[SMSItem] = []
    for r in range(HEADER_ROW + 1, ws.max_row + 1):
        qty = ws.cell(row=r, column=COL_QTY).value
        part = ws.cell(row=r, column=COL_PART).value
        desc = ws.cell(row=r, column=COL_DESC).value
        if qty is None and not part and not desc:
            continue
        items.append(SMSItem(row=r, quantity=qty or 0,
                             part_no=str(part or ""), description=str(desc or "")))
    return items


def write_sheet(template_path, out_path, rows: list[PricedRow], status: str) -> None:
    """Write a copy of the template with prices, ext, and audit columns filled."""
    wb = openpyxl.load_workbook(str(template_path))
    ws = wb.active
    for col, title in [(COL_STATUS, "Status"), (COL_SOURCE, "Source File"),
                       (COL_METHOD, "Match Method"), (COL_NOTES, "Notes/Review")]:
        ws.cell(row=HEADER_ROW, column=col, value=title)
    for row in rows:
        r = row.item.row
        ws.cell(row=r, column=COL_UNIT, value=row.unit_price)
        ws.cell(row=r, column=COL_EXT, value=row.ext_price)
        row_status = row.status if row.status != "PRICED" else status
        ws.cell(row=r, column=COL_STATUS, value=row_status)
        ws.cell(row=r, column=COL_SOURCE, value=", ".join(row.source_files))
        ws.cell(row=r, column=COL_METHOD, value=row.match_method)
        ws.cell(row=r, column=COL_NOTES, value=row.notes)
        if _needs_highlight(row):
            for col in range(COL_QTY, COL_NOTES + 1):
                ws.cell(row=r, column=col).fill = HIGHLIGHT
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_writer.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add invoice_pipeline/writer.py tests/test_writer.py
git commit -m "feat: SMS sheet reader and audit-column writer"
```

---

## Task 10: Orchestrator + CLI

**Files:**
- Create: `invoice_pipeline/run.py`
- Test: `tests/test_run.py`

- [ ] **Step 1: Write the failing test (LLM extractor injected)**

`tests/test_run.py`:
```python
import openpyxl

from invoice_pipeline.models import Charges, ExtractedInvoice, LineItem
from invoice_pipeline.run import run_pipeline


def _sheet(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Quantity", "Part No.", "Description", "Unit Price", "Extd PRICE"])
    ws.append([10, "METALUX-LHBS-1330", "Metalux LHBS", None, None])
    wb.save(str(path))


def test_end_to_end_prices_one_row(tmp_path, monkeypatch):
    # Build an SMS sheet and a fake invoice folder with one PDF.
    sms = tmp_path / "SMS.xlsx"
    _sheet(sms)
    inbox = tmp_path / "current"
    inbox.mkdir()
    (inbox / "electric.pdf").write_text("placeholder")

    def fake_extract(file, text, client=None):
        return ExtractedInvoice(
            file, "Electric", "USD",
            [LineItem("METALUX-LHBS-1330", "Metalux LHBS", 10, 85.75, 857.50)],
            Charges(shipping=24.93, tax=68.39), 950.82)

    def fake_ingest(folder):
        from invoice_pipeline.ingest import SourceDoc
        return [SourceDoc(str(inbox / "electric.pdf"), "text", "irrelevant")]

    result = run_pipeline(
        sms_path=sms, inbox=inbox, processed_dir=tmp_path / "processed",
        ledger_path=tmp_path / "ledger.json", pending_path=tmp_path / "pending.json",
        out_dir=tmp_path / "out",
        ingest_fn=fake_ingest, extract_fn=fake_extract, rate_provider=lambda c: 1.0,
    )

    # 950.82 * 1.08 / 10 = 102.69; ext = 102.69 * 10; below 2k -> PENDING
    assert result.status == "PENDING"
    out_wb = openpyxl.load_workbook(str(result.output_files[0]))
    ws = out_wb.active
    assert ws.cell(row=2, column=4).value == 102.69
    # invoice fully consumed (10 units) -> moved to processed
    assert (tmp_path / "processed" / "electric.pdf").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_run.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'invoice_pipeline.run'`

- [ ] **Step 3: Write minimal implementation**

`invoice_pipeline/run.py`:
```python
import argparse
from dataclasses import dataclass, field
from pathlib import Path

from invoice_pipeline.ingest import ingest_folder
from invoice_pipeline.extract import extract_invoice
from invoice_pipeline.currency import to_usd
from invoice_pipeline.match import match_row
from invoice_pipeline.price import contribution_for, price_item
from invoice_pipeline.ledger import Ledger
from invoice_pipeline.finalize import finalize, PendingStore
from invoice_pipeline.writer import read_sms_items, write_sheet
from invoice_pipeline.models import PricedRow


@dataclass
class RunResult:
    status: str
    total: float
    output_files: list[str] = field(default_factory=list)
    needs_vision: list[str] = field(default_factory=list)


def run_pipeline(sms_path, inbox, processed_dir, ledger_path, pending_path, out_dir,
                 ingest_fn=ingest_folder, extract_fn=extract_invoice,
                 rate_provider=None):
    """Run one pass: read sheet, extract invoices, price rows, ledger, finalize."""
    docs = ingest_fn(inbox)
    needs_vision = [d.file for d in docs if d.kind == "needs_vision"]

    invoices = []
    non_usd_files: dict[str, str] = {}   # file -> original currency (e.g. CNY)
    for d in docs:
        if d.kind != "text":
            continue
        inv = extract_fn(d.file, d.text)
        if inv.currency.upper() != "USD":
            non_usd_files[inv.file] = inv.currency.upper()
        if rate_provider is not None:
            inv = to_usd(inv, rate_provider)
        else:
            inv = to_usd(inv)
        invoices.append(inv)

    ledger = Ledger(ledger_path)
    for idx, inv in enumerate(invoices):
        ledger.register(f"{Path(inv.file).name}:{idx}", inv.file, inv.total_qty())

    rows: list[PricedRow] = []
    for item in read_sms_items(sms_path):
        m = match_row(item, invoices)
        if m.method == "none":
            note = "no confident match; candidates: " + " | ".join(m.candidates)
            rows.append(PricedRow(item, None, None, "NEEDS REVIEW", "none",
                                  [], notes=note))
            continue
        contrib = contribution_for(m.invoice, m.line)
        unit = price_item([contrib])
        ext = round(unit * item.quantity, 2)
        idx = invoices.index(m.invoice)
        ledger.allocate(f"{Path(m.invoice.file).name}:{idx}", m.line.qty)
        cur = non_usd_files.get(m.invoice.file)
        status = "PRICED" if cur is None else "REVIEW (CNY)"
        note = "" if cur is None else f"converted from {cur} @ 1 USD = 5.14; verify manually"
        rows.append(PricedRow(item, unit, ext, status, m.method,
                              [m.invoice.file], notes=note,
                              audit={"base": m.line.unit_price,
                                     "charges": m.invoice.charges.total()}))

    store = PendingStore(pending_path)
    fin = finalize(rows, store)

    out_dir = Path(out_dir)
    output_files: list[str] = []
    for n, sheet_rows in enumerate(fin.sheets, start=1):
        suffix = "" if len(fin.sheets) == 1 else f"_part{n}"
        out = out_dir / f"{Path(sms_path).stem}{suffix}.xlsx"
        write_sheet(sms_path, out, sheet_rows, fin.status)
        output_files.append(str(out))

    moved = ledger.move_consumed(processed_dir)
    ledger.save()

    return RunResult(status=fin.status, total=fin.total,
                     output_files=output_files, needs_vision=needs_vision)


def main():
    p = argparse.ArgumentParser(description="Invoice -> Excel pricing pipeline")
    p.add_argument("--sms", required=True, help="SMS sheet .xlsx (item list)")
    p.add_argument("--inbox", required=True, help="folder of source invoice PDFs")
    p.add_argument("--processed", default="processed")
    p.add_argument("--ledger", default="ledger.json")
    p.add_argument("--pending", default="pending.json")
    p.add_argument("--out", default="out")
    args = p.parse_args()
    res = run_pipeline(args.sms, args.inbox, args.processed, args.ledger,
                       args.pending, args.out)
    print(f"Status: {res.status}  Total: ${res.total:,.2f}")
    for f in res.output_files:
        print(f"  wrote {f}")
    for f in res.needs_vision:
        print(f"  NEEDS VISION (scanned, skipped): {f}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_run.py -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Run the whole suite**

Run: `pytest -q`
Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add invoice_pipeline/run.py tests/test_run.py
git commit -m "feat: pipeline orchestrator and CLI"
```

---

## Task 11: Live smoke test on the real SMS-0938 folder

**Files:**
- Create: `tests/test_smoke_sms0938.py`
- Create: `README.md`

- [ ] **Step 1: Write the smoke test (opt-in; needs ANTHROPIC_API_KEY)**

`tests/test_smoke_sms0938.py`:
```python
import os
from pathlib import Path

import pytest

from invoice_pipeline.run import run_pipeline

DATA = Path("Data/SMS-0938-invoice")
# Ground truth: every unit price on the original SMS-0938.pdf.
EXPECTED = {
    "020.005.723B": 440.21,
    "METALUX-LHBS-1330": 102.69,
    "boquillas": 9.59,
    "XS508B1NAL2": 59.68,
    "150102": 142.98,
    "DPA51CM44": 122.54,
    "T4E45OBM81190": 700.75,
    "1704A0014": 4.73,        # CNY-sourced (1 USD = 5.14 CNY)
    "100-NX209D10": 459.53,
    "810063398682": 187.37,
    "GB008": 15.11,
}
CNY_PARTS = {"1704A0014"}     # paid in CNY; allowed to differ -> highlight not fail


@pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"),
                    reason="live test needs ANTHROPIC_API_KEY")
@pytest.mark.skipif(not DATA.exists(), reason="sample data folder not present")
def test_output_matches_sms0938_pdf(tmp_path):
    """Assert one run on SMS-0938 reproduces the prices on SMS-0938.pdf.

    SMS-0938 totals ~$4,852 (> $2k), so it finalizes in a single run. Non-CNY
    rows must match exactly. CNY rows are flagged REVIEW (CNY) for manual
    verification; if their value also differs, that's tolerated (highlighted).

    NOTE: copy the data first — the pipeline moves consumed PDFs out of the
    inbox: `cp -R Data/SMS-0938-invoice /tmp/sms-smoke` and point DATA there.
    """
    import openpyxl
    res = run_pipeline(
        sms_path=DATA / "SMS-0938.xlsx", inbox=DATA,
        processed_dir=tmp_path / "processed",
        ledger_path=tmp_path / "ledger.json", pending_path=tmp_path / "pending.json",
        out_dir=tmp_path / "out",
    )
    ws = openpyxl.load_workbook(res.output_files[0]).active
    seen = {ws.cell(r, 2).value: (ws.cell(r, 4).value, ws.cell(r, 6).value)
            for r in range(2, ws.max_row + 1)}

    cny_discrepancies = []
    for part, price in EXPECTED.items():
        got, status = seen.get(part, (None, None))
        if part in CNY_PARTS:
            if got != pytest.approx(price, abs=0.01):
                cny_discrepancies.append(part)
                assert status and "CNY" in status, f"{part} differs but not flagged"
        else:
            assert got == pytest.approx(price, abs=0.01), f"non-CNY mismatch: {part}"
    if cny_discrepancies:
        print("CNY rows for manual review:", cny_discrepancies)
```

> Note: run against a **copy** of `Data/SMS-0938-invoice` — the pipeline moves
> consumed PDFs to `processed/`. The smoke test points `processed_dir` at
> `tmp_path`, but the source files are still moved out of the real folder, so
> copy first: `cp -R "Data/SMS-0938-invoice" /tmp/sms-smoke` and set `DATA`
> to the copy when running locally.

- [ ] **Step 2: Run the smoke test**

Run: `ANTHROPIC_API_KEY=... pytest tests/test_smoke_sms0938.py -v`
Expected: PASS (or SKIP if no key). Investigate any price mismatch before proceeding.

- [ ] **Step 3: Write `README.md`**

```markdown
# Invoice → Excel Pricing Pipeline

Fills unit/ext prices on an SMS invoice sheet from vendor PDFs.

## Setup
    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"
    export ANTHROPIC_API_KEY=sk-ant-...

## Run
    python -m invoice_pipeline.run --sms path/to/SMS.xlsx --inbox path/to/invoices

Outputs to `out/`, moves fully-consumed PDFs to `processed/`, keeps state in
`ledger.json` and `pending.json`. Sheets ≤ $2k are held (PENDING) and carried
forward; sheets > $5k are split in two.

## Test
    pytest -q                       # unit tests (no API calls)
    ANTHROPIC_API_KEY=... pytest tests/test_smoke_sms0938.py   # live accuracy check
```

- [ ] **Step 4: Commit**

```bash
git add tests/test_smoke_sms0938.py README.md
git commit -m "test: live accuracy smoke test + README"
```

---

## Self-Review Notes

- **Spec coverage:** §4 formula → Task 2 (with the exact worked values as tests).
  §5 modules → Tasks 1–10 one-to-one. §6 state → Tasks 5 (ledger), 6 (pending),
  10 (processed move). §7 control flow → Task 10. §8 edge cases → currency (T4),
  pack/pooling (T2), multi-line same part (T3), no-match review (T3/T10), scanned
  flag (T7). §10 testing → Tasks 2–11. §11 assumptions encoded (SMS sheet is input).
- **Types consistent:** `Contribution`, `ExtractedInvoice.total_qty()`,
  `MatchResult`, `PricedRow`, `FinalizeResult`, `RunResult` used identically
  across tasks.
- **No placeholders:** every code step is complete and runnable.
