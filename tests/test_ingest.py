import fitz  # PyMuPDF

from invoice_pipeline.ingest import ingest_folder


def _make_pdf(path, text):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()


def test_text_pdf_is_classified_text_with_extracted_content(tmp_path):
    _make_pdf(tmp_path / "a.pdf", "Invoice total 123.45")
    docs = ingest_folder(tmp_path)
    assert len(docs) == 1
    assert docs[0].kind == "text"
    assert "123.45" in docs[0].text
    assert docs[0].file.endswith("a.pdf")


def test_empty_pdf_is_flagged_needs_vision(tmp_path):
    _make_pdf(tmp_path / "blank.pdf", "   ")
    docs = ingest_folder(tmp_path)
    assert docs[0].kind == "needs_vision"
