from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

MIN_TEXT_CHARS = 20


@dataclass
class SourceDoc:
    file: str
    kind: str   # text | needs_vision
    text: str = ""


def ingest_folder(folder) -> list[SourceDoc]:
    """Extract text from every PDF in folder (non-recursive).

    Files whose extracted text is shorter than MIN_TEXT_CHARS are flagged
    'needs_vision' (likely scanned) and not given text content.
    """
    folder = Path(folder)
    paths = sorted(set(folder.glob("*.pdf")) | set(folder.glob("*.PDF")))
    docs: list[SourceDoc] = []
    for path in paths:
        with fitz.open(str(path)) as doc:
            text = "\n".join(page.get_text() for page in doc)
        if len(text.strip()) >= MIN_TEXT_CHARS:
            docs.append(SourceDoc(str(path), "text", text))
        else:
            docs.append(SourceDoc(str(path), "needs_vision"))
    return docs
