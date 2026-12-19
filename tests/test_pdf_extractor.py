"""Tests for page-aware PDF text extraction."""

import secrets
from unittest.mock import MagicMock, patch

import pytest
from pypdf import PdfWriter

from app.services import pdf_extractor
from app.services.pdf_extractor import (
    ExtractedDocument,
    ExtractedPage,
    PDFExtractionError,
    clean_extracted_text,
    extract_pdf_text,
    extract_pdf_text_async,
)


def create_blank_pdf(
    path,
    pages=1,
    encrypted=False,
):
    """Generate a real temporary PDF for extraction tests."""

    writer = PdfWriter()

    for _ in range(pages):
        writer.add_blank_page(
            width=612,
            height=792,
        )

    if encrypted:
        writer.encrypt(
            secrets.token_urlsafe(24)
        )

    with path.open("wb") as output:
        writer.write(output)

    return path


def create_mock_reader(page_texts):
    """Simulate PDF pages with predictable textual content."""

    reader = MagicMock()

    reader.is_encrypted = False

    pages = []

    for text in page_texts:
        page = MagicMock()

        page.extract_text.return_value = text

        pages.append(page)

    reader.pages = pages

    return reader


def test_clean_repeated_spaces():
    text = "ClarityAI     document     assistant"

    result = clean_extracted_text(text)

    assert result == "ClarityAI document assistant"


def test_clean_tabs():
    text = "Annual\t\tleave\tpolicy"

    result = clean_extracted_text(text)

    assert result == "Annual leave policy"


def test_clean_null_characters():
    text = "Company\x00 policy"

    result = clean_extracted_text(text)

    assert result == "Company policy"


def test_clean_excessive_newlines():
    text = "Section A\n\n\n\n\nSection B"

    result = clean_extracted_text(text)

    assert result == "Section A\n\nSection B"


def test_clean_windows_newlines():
    text = "First line\r\nSecond line\rThird line"

    result = clean_extracted_text(text)

    assert result == "First line\nSecond line\nThird line"


def test_preserve_meaningful_content():
    text = "Salary: ₹15,000.50 per month (2026)."

    result = clean_extracted_text(text)

    assert result == text


def test_single_page_extraction(tmp_path):
    path = create_blank_pdf(
        tmp_path / "single.pdf"
    )

    reader = create_mock_reader(
        ["Employee leave policy."]
    )

    with patch.object(
        pdf_extractor,
        "PdfReader",
        return_value=reader,
    ):
        result = extract_pdf_text(path)

    assert result.page_count == 1

    assert result.text_page_count == 1

    assert result.pages[0].page_number == 1

    assert result.pages[0].text == (
        "Employee leave policy."
    )


def test_multiple_page_extraction(tmp_path):
    path = create_blank_pdf(
        tmp_path / "multiple.pdf",
        pages=3,
    )

    reader = create_mock_reader(
        [
            "Introduction",
            "Leave policy",
            "Remote working policy",
        ]
    )

    with patch.object(
        pdf_extractor,
        "PdfReader",
        return_value=reader,
    ):
        result = extract_pdf_text(path)

    assert result.page_count == 3
    assert result.text_page_count == 3

    assert [
        page.page_number
        for page in result.pages
    ] == [1, 2, 3]


def test_blank_pages_preserve_original_numbers(tmp_path):
    path = create_blank_pdf(
        tmp_path / "blank-pages.pdf",
        pages=5,
    )

    reader = create_mock_reader(
        [
            "Introduction",
            "",
            "Employee benefits",
            "   ",
            "Conclusion",
        ]
    )

    with patch.object(
        pdf_extractor,
        "PdfReader",
        return_value=reader,
    ):
        result = extract_pdf_text(path)

    assert result.page_count == 5

    assert result.text_page_count == 3

    assert [
        page.page_number
        for page in result.pages
    ] == [1, 3, 5]


def test_total_character_count():
    document = ExtractedDocument(
        page_count=2,
        pages=(
            ExtractedPage(
                page_number=1,
                text="Hello",
            ),
            ExtractedPage(
                page_number=2,
                text="World",
            ),
        ),
    )

    assert document.total_characters == 10

    assert document.text_page_count == 2


def test_real_blank_pdf_rejected(tmp_path):
    path = create_blank_pdf(
        tmp_path / "blank.pdf"
    )

    with pytest.raises(
        PDFExtractionError,
        match="No extractable text",
    ):
        extract_pdf_text(path)


def test_encrypted_pdf_rejected(tmp_path):
    path = create_blank_pdf(
        tmp_path / "encrypted.pdf",
        encrypted=True,
    )

    with pytest.raises(
        PDFExtractionError,
        match="Encrypted",
    ):
        extract_pdf_text(path)


def test_missing_pdf_rejected(tmp_path):
    path = tmp_path / "missing.pdf"

    with pytest.raises(
        PDFExtractionError,
        match="not found",
    ):
        extract_pdf_text(path)


def test_corrupted_pdf_rejected(tmp_path):
    path = tmp_path / "corrupted.pdf"

    path.write_bytes(
        b"%PDF-1.7\nInvalid PDF content"
    )

    with pytest.raises(
        PDFExtractionError,
    ):
        extract_pdf_text(path)


def test_page_limit_rejected(tmp_path, monkeypatch):
    path = create_blank_pdf(
        tmp_path / "many-pages.pdf",
        pages=3,
    )

    monkeypatch.setattr(
        pdf_extractor.settings,
        "max_pdf_pages",
        2,
    )

    with pytest.raises(
        PDFExtractionError,
        match="page limit",
    ):
        extract_pdf_text(path)


@pytest.mark.anyio
async def test_async_pdf_extraction(tmp_path):
    path = create_blank_pdf(
        tmp_path / "async.pdf"
    )

    reader = create_mock_reader(
        ["Asynchronous extraction"]
    )

    with patch.object(
        pdf_extractor,
        "PdfReader",
        return_value=reader,
    ):
        result = await extract_pdf_text_async(path)

    assert result.page_count == 1

    assert result.pages[0].text == (
        "Asynchronous extraction"
    )