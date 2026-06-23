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
