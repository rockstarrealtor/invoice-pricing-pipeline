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
