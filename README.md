# Invoice → Excel Pricing Pipeline

Fills unit/ext prices on an SMS invoice sheet from heterogeneous vendor PDFs.
An LLM reads each PDF into structured fields; deterministic Python does all
arithmetic (`(base + charges/qty) × 1.08`), matching, the ledger, and the
$2k/$5k accounting.

## Setup
    python3 -m venv .venv && source .venv/bin/activate
    pip install -e ".[dev]"

## Two ways to run extraction
- **Subscription (Claude Code):** Claude Code reads the PDFs and supplies the
  structured extractions; no API key. Best for manual 1–2×/day runs.
- **Headless (API key):** the script calls Claude directly.
  `export ANTHROPIC_API_KEY=sk-ant-...` then run the CLI below.

## Run (headless)
    python -m invoice_pipeline.run --sms path/to/SMS.xlsx --inbox path/to/invoices

Outputs to `out/`, moves fully-consumed PDFs to `processed/`, keeps state in
`ledger.json` and `pending.json`. Sheets ≤ $2k are held (PENDING) and carried
forward across runs/days; sheets > $5k are split into two halves. Rows priced
from a non-USD (e.g. CNY) invoice are flagged `REVIEW (CNY)` and highlighted
yellow for manual verification (fixed rate: 1 USD = 5.14 CNY).

Matching is part-number first, then a confident fuzzy-description match
(`token_set_ratio` ≥ 80). When no confident match exists, the row is still
**patched with the closest line** (ranked by `WRatio`, which handles terse
vendor descriptions better) and flagged `REVIEW` + highlighted yellow so a human
verifies the best-guess price rather than seeing a blank. Only rows with no
candidate line at all are left blank as `NEEDS REVIEW`.

## Test
    pytest -q                                                  # unit tests (no API)
    ANTHROPIC_API_KEY=... pytest tests/test_smoke_sms0938.py   # live accuracy check
