import re
from dataclasses import dataclass, field
from typing import Optional

from rapidfuzz import fuzz

from invoice_pipeline.models import ExtractedInvoice, LineItem, SMSItem

DESC_THRESHOLD = 80.0   # token_set_ratio required for a *confident* desc match


@dataclass
class MatchResult:
    method: str                       # part | description | low_confidence | none
    invoice: Optional[ExtractedInvoice] = None
    line: Optional[LineItem] = None
    score: float = 0.0
    candidates: list[str] = field(default_factory=list)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def part_matches(line: LineItem, want_norm: str) -> bool:
    """True if any of the line's identifiers matches the wanted part number.

    Matches on normalized equality or either string contained in the other,
    across part_no and every alternate identifier (buyer item number, SKU, ...).
    """
    if not want_norm:
        return False
    for key in line.part_keys():
        lp = _norm(key)
        if lp and (lp == want_norm or want_norm in lp or lp in want_norm):
            return True
    return False


def description_matches(item: SMSItem, invoices: list[ExtractedInvoice],
                        min_score: float = DESC_THRESHOLD):
    """Every confident description candidate as (invoice, line, score), best first.

    A *confident* match is token_set_ratio >= min_score. Returning all of them
    (rather than just the single best) lets the caller assign competing invoices
    by quantity and consume each once, instead of reusing one invoice's unit
    price across several SMS rows.
    """
    out = []
    for inv in invoices:
        for line in inv.line_items:
            s = fuzz.token_set_ratio(item.description, line.description)
            if s >= min_score:
                out.append((inv, line, s))
    out.sort(key=lambda t: t[2], reverse=True)
    return out


def match_row(item: SMSItem, invoices: list[ExtractedInvoice]) -> MatchResult:
    """Match an SMS row to a source invoice line.

    1. Part No: normalized equality, or either string contained in the other.
    2. Confident desc match: token_set_ratio above DESC_THRESHOLD (conservative,
       avoids false positives from short shared substrings).
    3. Below threshold but a candidate exists: method='low_confidence' carrying
       the closest line (ranked by WRatio, which is better at picking the true
       source among terse/abbreviated vendor descriptions) so the caller can
       patch the price and flag it for review.
    4. No candidate lines at all: method='none'.
    """
    want_part = _norm(item.part_no)
    if want_part:
        for inv in invoices:
            for line in inv.line_items:
                if part_matches(line, want_part):
                    return MatchResult("part", inv, line, 100.0)

    confident = MatchResult("none", score=0.0)   # best by token_set_ratio
    closest = MatchResult("none", score=0.0)      # best by WRatio (for patching)
    scored: list[tuple[float, str]] = []
    for inv in invoices:
        for line in inv.line_items:
            ts = fuzz.token_set_ratio(item.description, line.description)
            wr = fuzz.WRatio(item.description, line.description)
            scored.append((ts, line.description))
            if ts > confident.score:
                confident = MatchResult("description", inv, line, ts)
            if wr > closest.score:
                closest = MatchResult("low_confidence", inv, line, wr)

    if confident.score >= DESC_THRESHOLD:
        return confident

    candidates = [d for _, d in sorted(scored, reverse=True)[:3]]
    if closest.line is not None:
        # Closest available line; not confident enough to auto-price silently.
        return MatchResult("low_confidence", closest.invoice, closest.line,
                           closest.score, candidates=candidates)
    return MatchResult("none", candidates=candidates)
