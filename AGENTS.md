# AGENTS.md — Operating Guide for the Invoice → Excel Pricing Pipeline

This file is the handover guide. It is written for **Claude Code** (and the human
running it) to pick up this repo on a fresh machine and reproduce a full monthly
run end-to-end. If you are an agent, read this whole file before acting.

---

## 1. What this repo does

Each month a customer (SMS) sends a spreadsheet listing parts they ordered
(quantity, part number, description) with **empty price columns**. We also have a
folder of the underlying **vendor invoices** (Digi-Key, Mouser, McMaster, Jameco,
RS, eBay, Amazon, Home Depot, …) as heterogeneous PDFs.

The pipeline fills the SMS sheet's unit and extended prices by matching each SMS
row to the vendor invoice(s) that supplied it, then pricing it as:

```
unit = (sum of product line_totals + all charges) / total pieces × 1.08
```

(8% markup; charges = freight + tax + handling + tariff − discount.) A
deterministic Python core does all arithmetic, matching, the unit ledger, and the
$2k/$5k accounting. **An LLM only reads each PDF into structured fields** — it
never does math.

---

## 2. Two ways to run extraction

| Mode | When | How the PDF gets read |
|------|------|------------------------|
| **Subscription (Claude Code)** | Manual 1–2×/day runs, no API key | **You, the agent, read the PDFs** and supply the structured extractions directly. This is the primary, expected workflow. |
| **Headless (API key)** | Automated/unattended | `export ANTHROPIC_API_KEY=sk-ant-...`; the code calls Claude (`claude-sonnet-4-6`) itself. |

If no `ANTHROPIC_API_KEY` is set, you **must** use subscription mode (Section 5).

---

## 3. First-time setup (any machine)

Requires Python ≥ 3.11.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                      # expect: 41 passed, 1 skipped
```

The 1 skipped test is a live API smoke test; it only runs with an API key.

Sanity-check the deterministic core against a known-good batch (no API key needed —
this script hard-codes the SMS-0938 extractions):

```bash
python scripts/accuracy_check_sms0938.py     # expect: ALL MATCH SMS-0938.pdf
```

If both of those pass, the environment is good.

---

## 4. Headless run (when you have an API key)

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python -m invoice_pipeline.run \
    --sms  "Data/SMS-0940-invoice/SMS-0940.xlsx" \
    --inbox "Data/SMS-0940-invoice"
```

Outputs to `out/`, moves fully-consumed PDFs to `processed/`, writes
`ledger.json` / `pending.json`. Done. (The rest of this guide is about the
subscription mode, which is more involved.)

---

## 5. Subscription run (Claude Code, no API key) — the main workflow

This is what you do for a new batch, e.g. **SMS-0940**. Mirror the existing
`scripts/run_sms0939.py` — it is the worked reference example.

### Step 1 — Convert the SMS PDF to the input sheet

The SMS arrives as a PDF (e.g. `SMS-0940.pdf`). Read it and write an `.xlsx`
whose line-item table has the header row `Quantity | Part No. | Description |
Unit Price | Extd PRICE`. Leave Unit/Ext blank — the pipeline reads only
qty/part/description and overwrites the price columns. (Any invoice header block
above the table is fine; `find_header_row` skips it.)

### Step 2 — Read every vendor PDF and build the extractions

For **each** vendor PDF in the batch folder (skip the SMS sheet PDF itself, and
ignore `.msg`/`.png` — only `*.pdf`/`*.PDF` are ingested), produce one
`ExtractedInvoice`. For many PDFs at once, dispatch parallel sub-agents (one per
small group of files) and have each return Python literals in this exact shape:

```python
"<exact-basename.pdf>": inv("USD",
    [LineItem("PRIMARY_PART","description", QTY, UNIT_PRICE, LINE_TOTAL,
              pack_size=1, alt_part_nos=["BUYER_ITEM_NO", "VENDOR_SKU"])],
    Charges(shipping=0.0, tax=0.0, other=0.0, discount=0.0)),
```

**Extraction rules (these are the hard-won gotchas — follow them exactly):**

- **Products only in `line_items`.** Freight, tax, handling, tariff, packaging,
  fees, and discounts go into `Charges` (0 if absent). Never put a charge line
  as a product.
- **Capture EVERY identifier.** Invoices often show several per line — a
  buyer/customer **"Item number"**, the manufacturer P/N, a vendor SKU, a
  catalog/model #. Put one in `part_no` and **all the rest in `alt_part_nos`**.
  This matters: the SMS part number frequently appears only in the buyer
  item-number column (e.g. Jameco `salesInv21153585.pdf` lists item `2356279`,
  which is the SMS part, while `part_no` is the mfg P/N). Matching tries all of
  them, so capturing the buyer item number turns a fuzzy/REVIEW row into a clean
  match.
- **`pack_size` = pieces per invoice unit.** Set it to N **only** when the SMS
  quantity counts individual pieces but the invoice sells N-piece packs (e.g.
  "10PCS"). If the SMS quantity equals the invoice quantity (same unit of sale),
  `pack_size = 1` — even if the listing says "30 Pack" or "2 Pcs". Sanity test:
  `SMS qty ÷ invoice qty` should equal `pack_size`. Getting this wrong silently
  mis-prices the row.
- **Currency:** record the invoice's own ISO code; do **not** convert. Non-USD
  invoices (e.g. CNY) are converted by the code at a fixed rate
  (1 USD = 5.14 CNY) and flagged `REVIEW (CNY)` + highlighted for manual check.
- Do not compute markups. The code applies ×1.08.

### Step 3 — Write the run script

Copy `scripts/run_sms0939.py` to `scripts/run_sms0940.py` and change:
- `DATA` → the new batch folder
- `SMS_PDF` → the new SMS sheet PDF basename
- the `EX` dict → your Step-2 extractions
- the `sms_path=` → the `.xlsx` from Step 1

`my_ingest` forces every known PDF to be treated as text (so your extractions are
used even for scanned PDFs) and drops the SMS sheet itself; `my_extract` stamps
the real file path onto each extraction. Leave that plumbing as-is.

### Step 4 — Run and review

```bash
source .venv/bin/activate
python scripts/run_sms0940.py
```

Read the printed table. Row statuses mean:

| Status | Meaning | Action |
|--------|---------|--------|
| `READY TO SEND` / `PENDING` | Confident match (part or strong description). | none |
| `REVIEW` (yellow) | Low-confidence match — priced with the closest line as a best guess. | verify the price/source manually |
| `NEEDS REVIEW` (blank) | No candidate invoice line at all. | source it manually |
| `REVIEW (CNY)` (yellow) | Priced from a non-USD invoice. | verify FX |

**Leftover-invoice signal:** after a run, any vendor PDF still in the batch
folder (not moved to `processed/`) means its units were never matched to an SMS
row — a real flag that a row is under-sourced. Investigate before shipping.

### Step 5 — Verify before handing off

Spot-check against the SMS PDF if it already carries prices (some do). Unit
prices should match exactly. Extended prices may differ by a few cents: the
pipeline rounds the unit first then multiplies (`round(unit) × qty`), whereas
some source sheets round once at the end. This is expected and was accepted on
SMS-0939; do not treat ≤ a few cents of ext drift as an error.

---

## 6. How matching works (so you can predict results)

Per SMS row, in order:
1. **Part number** — normalized equality or containment, tested against `part_no`
   **and every `alt_part_nos`** entry. If matched, the quantity-aware pricer
   (`assign.py`) pools multi-line / cross-invoice cases and, when several SMS
   rows share a part, assigns each the invoice whose piece-count is closest.
2. **Confident description** — `token_set_ratio ≥ 80`. When several invoices
   share a description, the row draws from the one whose shipped quantity is
   closest **and that still has unconsumed units** (consumption-aware), so one
   invoice's unit price is never reused to cover units it didn't bill.
3. **Low-confidence** — below threshold: patched with the closest line (ranked by
   `WRatio`, which handles terse vendor descriptions better) and flagged
   `REVIEW`.
4. **None** — no candidate line: left blank `NEEDS REVIEW`.

Accounting (`finalize.py`): a batch totalling ≤ $2k is held `PENDING` and carried
forward across runs (in `pending.json`) until it clears $2k; > $5k is split into
two sheets.

---

## 7. Repo layout

```
invoice_pipeline/      deterministic core (no LLM math)
  ingest.py            PDF text extraction (PyMuPDF); flags scanned PDFs
  extract.py           LLM extraction schema + prompt + parse_extraction()
  models.py            dataclasses (LineItem.alt_part_nos, etc.)
  match.py             part_matches(), description_matches(), match_row()
  assign.py            quantity-aware, invoice-grouped pricer
  price.py             charge allocation + ×1.08 markup
  ledger.py            per-invoice unit accounting; move-to-processed
  finalize.py          $2k hold / carry-over / $5k split
  writer.py            reads SMS sheet, writes priced sheet + audit columns
  run.py               orchestrator + CLI (run_pipeline)
scripts/
  accuracy_check_sms0938.py   golden-batch check (no API key)
  run_sms0939.py              worked subscription-mode example
tests/                 41 unit tests; pytest
Data/                  batch folders (see Section 8 — mostly NOT in git)
out/                   generated priced sheets (gitignored)
```

---

## 8. Git conventions & what NOT to commit

`.gitignore` already excludes generated/run state: `processed/`, `ledger.json`,
`pending.json`, `out/`, `~$*.xlsx`, `.DS_Store`, `__pycache__/`, `.venv/`.

- **Commit:** code, tests, scripts, docs.
- **Do NOT commit the `Data/` batch churn.** Running the pipeline *moves* source
  PDFs into the gitignored `processed/`; a blanket `git add` would delete those
  source invoices from version control. Treat batch folders as data, not code.
- Source invoice PDFs/`.msg` are input data — keep them on disk / in shared
  storage, but don't let a pipeline run rewrite their git state.
- Commit messages end with the `Co-Authored-By` trailer; branch off `main` for
  feature work rather than committing to it directly.

---

## 9. Quick checklist for a new batch

```
[ ] source .venv/bin/activate  (or do Section 3 setup first)
[ ] pytest -q                                   → 41 passed
[ ] python scripts/accuracy_check_sms0938.py    → ALL MATCH
[ ] Convert SMS-XXXX.pdf → SMS-XXXX.xlsx (blank price cols)
[ ] Extract every vendor PDF (alt_part_nos + pack_size rules)
[ ] Copy run_sms0939.py → run_sms0940.py; fill EX dict + paths
[ ] python scripts/run_smsXXXX.py
[ ] Review REVIEW / NEEDS REVIEW rows and leftover invoices in the folder
[ ] Verify unit prices vs SMS PDF if available
[ ] Hand off out/SMS-XXXX.xlsx
```
