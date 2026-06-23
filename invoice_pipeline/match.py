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
