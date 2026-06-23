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
