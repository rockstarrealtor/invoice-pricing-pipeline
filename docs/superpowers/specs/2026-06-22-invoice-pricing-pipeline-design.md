# Invoice → Excel Pricing Pipeline — Design

**Date:** 2026-06-22
**Status:** Draft for review
**Working dir:** `/Users/yogi/code/automations/javier`

## 1. Overview

A pipeline that fills the unit prices on an SMS invoice sheet (`.xlsx`) by reading
the cost basis from a folder of heterogeneous vendor source invoices (PDF, and
later PNG/MSG), applying a fixed pricing formula with an 8% markup, and managing
the accounting state around it (incremental accumulation, $2k/$5k thresholds,
per-unit ledger, and move-to-processed so invoices are never double-counted).

Vendors change frequently and have no standard layout, so **reading the invoices
is done by an LLM (Claude API) and all arithmetic is done by deterministic
Python**. The LLM only extracts structured fields; it never computes prices.

## 2. Goals / Non-goals

**Goals**
- For each item row on the SMS sheet, compute the correct **Unit Price** and set
  **Ext Price = Unit Price × Quantity**.
- Be robust to new/unseen vendor layouts (LLM extraction, not hardcoded parsers).
- Never produce a silently-wrong price: low-confidence matches are flagged
  `NEEDS REVIEW` with candidate guesses, price left blank.
- Track source-invoice units so each invoice is consumed exactly once and moved
  to `/processed` only when fully accounted for.
- Apply business rules: hold sheets ≤ $2k, split sheets > $5k.

**Non-goals**
- No OCR pipeline build-out in v1 (scanned PDFs are flagged; vision fallback is a
  later add). The PNG snapshots and MSG emails in the current folder are redundant
  copies of data already present in the PDFs, so v1 reads PDFs only.
- No automatic sending of invoices — the pipeline marks `READY TO SEND`, a human
  sends.
- No currency rate lookup service — non-USD invoices prompt the user for a rate.

## 3. Inputs and Outputs

**Inputs**
- An SMS sheet `.xlsx` listing item rows: `Quantity`, `Part No.`, `Description`
  (Unit Price / Ext Price blank). This is the authoritative list of *what* to
  bill and *how many*.
- A folder of source invoices (PDFs) providing the cost basis.

**Outputs**
- The SMS sheet with `Unit Price` and `Ext PRICE` filled, plus added columns:
  `Status`, `Source File`, `Match Method` (part/desc), `Notes/Review`.
- Fully-consumed source invoices moved to `/processed`.
- Updated state files (`ledger.json`, `pending.json`).
- If the sheet exceeds $5k, two output sheets (split into halves).

## 4. The Pricing Formula (validated against existing SMS-0938 sheet)

```
extra_charges = shipping + tax + other_fees − discounts          # per invoice
per_unit_cost = base_unit_price + extra_charges / total_qty_units # total_qty = sum of unit quantities on that invoice
unit_price    = per_unit_cost × 1.08                              # 8% markup
ext_price     = unit_price × sheet_quantity
```

- **Divisor** is the total quantity of *units* on the invoice (validated: e.g.
  Electricbargin, 1 line of qty 10 → divide charges by 10).
- **Pack size**: when a line is sold as an N-pack (e.g. "10PCS ..."), one invoice
  unit = N pieces. If the SMS sheet tracks pieces, the per-piece divisor is
  `invoice_qty × pack_size`.
- **Pooling**: a single SMS item may be supplied by more than one invoice (e.g.
  the ball valve: invoice A qty 10 packs + invoice B qty 4 packs = 140 pieces).
  Pool the cost (and charges) of all contributing invoices, divide by total
  pieces.

**Worked confirmations** (each reproduces the current sheet exactly):

| Item | Source | base | + charges/qty | ×1.08 | sheet |
|---|---|---|---|---|---|
| METALUX-LHBS | Electricbargin | 85.75 | +(68.39+24.93)/10 | 102.69 | 102.69 ✓ |
| Multifan T4E45 | Vostermans | 562.84 | +86.00/1 | 700.75 | 700.75 ✓ |
| boquillas | Amazon order-doc | 6.88 | +4.00/2 | 9.59 | 9.59 ✓ |
| XS508B1NAL2 | eBay | 39.00 | +16.26/1 | 59.68 | 59.68 ✓ |
| Wera 150102 | Amazon Order Details | 122.87 | +19.04/2 | 142.98 | 142.98 ✓ |
| GB008 Glarks | Amazon_Glarks | 13.99 | +0 | 15.11 | 15.11 ✓ |

## 5. Modules

Each module has one job, a typed interface, and is independently testable.

1. **ingest** — scan the invoice folder; extract text per PDF (PyMuPDF). Classify
   each file: `text` (usable text extracted) or `needs_vision` (scanned / empty
   text → flagged, not processed in v1).
2. **extract** *(only LLM step)* — per source doc, one Claude call (Sonnet 4.6
   default) constrained by a strict JSON schema returning:
   `{vendor, currency, line_items:[{part_no, description, qty, unit_price,
   line_total, pack_size}], charges:{shipping, tax, other, discount},
   invoice_total}`. The LLM reads only; no arithmetic. Schema validation +
   model retry guarantees shape.
3. **currency** — if `currency != "USD"`, pause and prompt the user for the
   exchange rate, convert all monetary fields to USD, record the rate used.
4. **match** — for each SMS row: normalized **Part No** (exact, then contains)
   → fallback fuzzy **Description** (rapidfuzz, threshold). Below threshold →
   `NEEDS REVIEW` with top-N candidate guesses; price left blank.
5. **price** *(pure Python)* — the §4 formula; handles pack-size and multi-invoice
   pooling. Produces `unit_price`, `ext_price`, and an audit trail
   (`base`, `charges`, `divisor`, `contributing_invoices`).
6. **ledger** (`ledger.json`) — per source invoice: `invoice_id`, `file`,
   `total_units`, `remaining_units`, `allocations[]`. Each SMS row that draws on
   an invoice decrements `remaining_units`. When an invoice reaches `0` →
   **move file to `/processed`** (removed from the current folder).
7. **finalize** — sum Ext Prices for the sheet:
   - **≤ $2k** → `Status = PENDING`; persist rows to `pending.json`.
   - **> $2k** → `Status = READY TO SEND`. If carry-over existed in
     `pending.json`, merge it in first, then re-evaluate.
   - **> $5k** → split line items into **two halves** → two output sheets.
8. **writer** — fill `Unit Price` + `Ext PRICE`, write `Status / Source File /
   Match Method / Notes` columns; original sheet preserved (write to a copy).
9. **run** — CLI orchestrator for one pass; wires ingest → extract → currency →
   match → price → ledger → finalize → writer.

## 6. Persistent State

- **`ledger.json`** — per-invoice unit accounting; survives across runs.
- **`pending.json`** — carry-over for sub-$2k sheets. **Persists across days**;
  rows accumulate until the merged total crosses $2k, then finalize. Never
  auto-finalizes on a timer.
- **`/processed/`** — destination for fully-consumed source files. When every
  entry on the output sheet is accounted for, all referenced invoices have moved
  here and the current folder is left clean of source invoices.

## 7. Control Flow (one run)

```
load ledger.json, pending.json
ingest folder → [text docs], [needs_vision flagged]
for each text doc: extract (LLM) → struct  → (currency convert if needed)
match each SMS row → source line(s)          → confident | NEEDS REVIEW
price confident rows (Python)                → unit, ext, audit
update ledger (decrement units; collect fully-consumed files)
merge pending.json rows into this sheet
total = Σ ext
  if total ≤ 2000:  Status=PENDING; write rows to pending.json
  elif total > 5000: split into two halves → two sheets; Status=READY
  else:             Status=READY
write output sheet(s); move fully-consumed files → /processed
save ledger.json, pending.json
```

## 8. Edge Cases

- **Non-USD invoice** (e.g. Alibaba/T-Share CNY ball valve) → prompt for rate;
  pool across the two CNY invoices; divide by 140 pieces (14 packs × 10).
- **Same part on multiple lines at different prices** (e.g. 3842168820 qty 14 and
  qty 2) → each SMS line matches its own source line; ledger tracks separately.
- **Partial consumption** — invoice has more units than the sheet needs → stays
  in current folder with `remaining_units > 0`.
- **No confident match** → blank price, `NEEDS REVIEW`, candidate guesses listed.
- **Scanned PDF** → flagged `needs_vision`, surfaced in Notes, not auto-priced.

## 9. Tech Choices

- **PDF text:** PyMuPDF (`fitz`) — fast, already validated on this folder.
- **LLM:** Claude API, `claude-sonnet-4-6` default for extraction (accuracy is
  ample for reading line items + charges); structured outputs via
  `output_config.format` / `messages.parse()` with a strict JSON schema.
- **Fuzzy match:** rapidfuzz.
- **Excel:** openpyxl.
- **Cost:** ~$0.20–0.45 per run; ~$8–26/month at 1–2 runs/day.

## 10. Testing

- Unit tests for **price** (formula, pack-size, pooling, markup) using the §4
  worked examples as fixtures — these are ground truth.
- Unit tests for **ledger** (decrement, fully-consumed → move, partial stays).
- Unit tests for **finalize** ($2k hold, carry-over merge, $5k two-way split).
- **match** tests with part-no hits, description fallbacks, and below-threshold
  → review.
- **extract** is mocked in tests (recorded JSON fixtures from the current folder);
  a separate live smoke test runs against the real SMS-0938 folder and asserts
  the computed prices equal the known sheet values.

## 11. Open Assumptions

- The SMS sheet is the **input list** (we look up prices for its rows), not
  generated from the invoices. Confirmed by the workflow framing.
- v1 reads PDFs only; PNG/MSG are redundant and skipped. Vision fallback for
  scanned PDFs is a later increment.
