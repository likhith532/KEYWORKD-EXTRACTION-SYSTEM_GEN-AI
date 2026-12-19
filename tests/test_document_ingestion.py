from io import BytesIO

import pytest
from docx import Document as DocxDocument

from document_ingestion import DocumentIngestionError, extract_document, normalize_text


def test_txt_upload_extracts_and_normalizes_utf8_text():
    text, source_type, metadata = extract_document(
        "research.txt", b"\xef\xbb\xbf  Artificial   intelligence\r\n\r\n in education.  "
    )
    assert text == "Artificial intelligence\n\nin education."
    assert source_type == "txt"
    assert metadata["original_filename"] == "research.txt"
    assert metadata["extracted_character_count"] == len(text)


def test_docx_upload_extracts_paragraphs_and_tables():
    document = DocxDocument()
    document.add_paragraph("Natural language processing supports research discovery.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Keywords"
    table.cell(0, 1).text = "Information retrieval"
    stream = BytesIO()
    document.save(stream)
    text, source_type, metadata = extract_document("paper.docx", stream.getvalue())
    assert "Natural language processing" in text
    assert "Keywords | Information retrieval" in text
    assert source_type == "docx"
    assert metadata["file_size_bytes"] > 0


@pytest.mark.parametrize("filename,payload", [
    ("script.exe", b"not a document"),
    ("paper.pdf", b"not a valid PDF"),
    ("paper.txt", b"\xff\xfe"),
    ("empty.txt", b""),
    ("short.txt", b"tiny"),
])
def test_invalid_or_unsupported_documents_are_rejected(filename, payload):
    with pytest.raises(DocumentIngestionError):
        extract_document(filename, payload)


def test_upload_size_limit_is_enforced():
    with pytest.raises(DocumentIngestionError, match="2 MB"):
        extract_document("large.txt", b"x" * (2 * 1024 * 1024 + 1))


def test_extracted_character_limit_is_enforced():
    with pytest.raises(DocumentIngestionError, match="50,000"):
        normalize_text("x" * 50_001)


def test_normalization_removes_nulls_and_excessive_blank_lines():
    assert normalize_text("Research\x00\n\n\nmethods and findings.") == "Research\n\nmethods and findings."
