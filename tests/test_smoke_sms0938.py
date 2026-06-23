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

    NOTE: copy the data first -- the pipeline moves consumed PDFs out of the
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
