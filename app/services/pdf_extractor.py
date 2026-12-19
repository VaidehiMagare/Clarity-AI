"""Page-wise PDF text extraction for the ClarityAI RAG pipeline."""

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.config import DocumentSettings


settings = DocumentSettings()


class PDFExtractionError(ValueError):
    """Raised when meaningful PDF text cannot be extracted."""


@dataclass(frozen=True)
class ExtractedPage:
    """Text extracted from one original PDF page."""

    page_number: int
    text: str


@dataclass(frozen=True)
class ExtractedDocument:
    """Complete page-wise extraction result."""

    page_count: int
    pages: tuple[ExtractedPage, ...]

    @property
    def text_page_count(self) -> int:
        """Return the number of pages containing text."""

        return len(self.pages)

    @property
    def total_characters(self) -> int:
        """Return the total number of extracted characters."""

        return sum(
            len(page.text)
            for page in self.pages
        )


def clean_extracted_text(text: str) -> str:
    """Normalize PDF whitespace while preserving paragraphs."""

    # Remove null characters unsupported by PostgreSQL text.
    text = text.replace("\x00", "")

    # Normalize different newline formats.
    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    # Replace non-breaking spaces.
    text = text.replace("\u00a0", " ")

    # Collapse repeated spaces and tabs.
    text = re.sub(r"[ \t]+", " ", text)

    # Remove unnecessary whitespace surrounding line breaks.
    text = re.sub(r" *\n *", "\n", text)

    # Preserve paragraph boundaries without excessive blank lines.
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def extract_pdf_text(
    file_path: Path,
) -> ExtractedDocument:
    """Extract cleaned text while retaining original page numbers."""

    extracted_pages: list[ExtractedPage] = []

    try:
        with file_path.open("rb") as pdf_file:

            reader = PdfReader(
                pdf_file,
                strict=True,
            )

            if reader.is_encrypted:
                raise PDFExtractionError(
                    "Encrypted PDFs cannot be processed."
                )

            page_count = len(reader.pages)

            if page_count == 0:
                raise PDFExtractionError(
                    "The PDF contains no pages."
                )

            if page_count > settings.max_pdf_pages:
                raise PDFExtractionError(
                    "The PDF exceeds the permitted page limit."
                )

            # Start from 1 to match the original PDF page numbers.
            for page_number, page in enumerate(
                reader.pages,
                start=1,
            ):
                raw_text = page.extract_text() or ""

                cleaned_text = clean_extracted_text(
                    raw_text
                )

                # Ignore blank pages without renumbering others.
                if not cleaned_text:
                    continue

                extracted_pages.append(
                    ExtractedPage(
                        page_number=page_number,
                        text=cleaned_text,
                    )
                )

    except PDFExtractionError:
        raise

    except FileNotFoundError as exc:
        raise PDFExtractionError(
            "The stored PDF file was not found."
        ) from exc

    except PermissionError as exc:
        raise PDFExtractionError(
            "The stored PDF file cannot be accessed."
        ) from exc

    except (
        PyPdfError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise PDFExtractionError(
            "Unable to extract text from the PDF."
        ) from exc

    # Scanned or image-only PDFs may contain no readable text.
    if not extracted_pages:
        raise PDFExtractionError(
            "No extractable text was found in the PDF."
        )

    return ExtractedDocument(
        page_count=page_count,
        pages=tuple(extracted_pages),
    )


async def extract_pdf_text_async(
    file_path: Path,
) -> ExtractedDocument:
    """Perform PDF extraction outside the async event loop."""

    return await asyncio.to_thread(
        extract_pdf_text,
        file_path,
    )