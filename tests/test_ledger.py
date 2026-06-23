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
