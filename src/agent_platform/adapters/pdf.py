"""Reads the text of a PDF. Run as a program, through page_reader, never in our own process."""

import re

import pypdfium2  # pyright: ignore[reportMissingTypeStubs]
import pypdfium2.raw as pdfium  # pyright: ignore[reportMissingTypeStubs]

from agent_platform.adapters.worker import LockedError, serve

# LaTeXiT, a Mac equation editor, hides the source of each formula in the page, as thousands of
# characters of code.
_HIDDEN = re.compile(r"<latexit[^>]*>[^<]*</latexit>")


def _text(document: pypdfium2.PdfDocument, index: int) -> str:
    try:
        text = document[index].get_textpage().get_text_range()
    except pypdfium2.PdfiumError:
        # One damaged page must not lose the others. It's reported as having no text.
        return ""
    # Some fonts store the hyphen they draw as U+00AD. Everywhere else that one is invisible, and
    # taken out, which would turn "10-15" into "1015".
    return _HIDDEN.sub("", text).replace("\u00ad", "-")


def read_pdf(content: bytes) -> list[tuple[str, str]]:
    """The heading and the text of each page, in order."""
    try:
        document = pypdfium2.PdfDocument(content)
    except pypdfium2.PdfiumError as exc:
        if exc.err_code == pdfium.FPDF_ERR_PASSWORD:  # pyright: ignore[reportUnknownMemberType]
            raise LockedError from exc
        raise
    return [(f"Page {index + 1}", _text(document, index)) for index in range(len(document))]


if __name__ == "__main__":
    serve(read_pdf)
