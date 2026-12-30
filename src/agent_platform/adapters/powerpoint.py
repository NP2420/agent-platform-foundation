"""Reads the text of a PowerPoint file. Run as a program, through page_reader, never in our own
process.
"""

import io
import zipfile
from collections.abc import Iterator
from itertools import groupby
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

from pptx import Presentation
from pptx.opc.package import Part
from pptx.slide import Slide

from agent_platform.adapters.equations import MATH, equation_text, grouped, joined
from agent_platform.adapters.worker import LockedError, serve

# A small file can unpack to far more than this. Real decks hold pictures, which barely shrink.
MAX_UNPACKED = 500_000_000
# How a file locked with a password starts, and what it holds in place of the slides.
_OLD_FORMAT = b"\xd0\xcf\x11\xe0"
_LOCKED_MARK = "EncryptedPackage".encode("utf-16-le")

_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_SLIDE = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_FOOTERS = {"ftr", "dt", "sldNum"}


def _parse(part: Part) -> Element:
    # Safe from XML bombs: the parser limits them, and this process has a memory limit.
    root = ElementTree.fromstring(part.blob)  # noqa: S314
    for parent in list(root.iter()):
        for old in parent.findall(_FALLBACK):
            # The same thing again, for programs too old to show the first.
            parent.remove(old)
    return root


def _job(box: Element) -> str | None:
    """What a box is for on its slide, such as "title", if the slide's layout says."""
    job = box.find(f"{_SLIDE}nvSpPr/{_SLIDE}nvPr/{_SLIDE}ph")
    return None if job is None else job.get("type")


def _raised(run: Element) -> str:
    """How to write a run that sits above the line, or below it."""
    settings = run.find(f"{_DRAWING}rPr")
    height = "" if settings is None else settings.get("baseline", "")
    if not height.strip("-0.%"):
        return ""
    return "_" if height.startswith("-") else "^"


def _pieces(element: Element) -> Iterator[tuple[str, bool]]:
    """What the element holds, for joined()."""
    for sign, runs in groupby(element, _raised):
        if not sign:
            yield from ((_text(run), run.tag != f"{_DRAWING}r") for run in runs)
        # A raised 3 after a 10 must not read as 103. A raised 10 can be stored as two runs, and is
        # still one power.
        elif text := "".join(map(_text, runs)).strip():
            yield f"{sign}{grouped(text)}", True


def _text(element: Element) -> str:
    """The words and equations in a paragraph."""
    if element.tag.startswith(MATH):
        return equation_text(element)
    if element.tag == f"{_DRAWING}t":
        return element.text or ""
    if element.tag == f"{_DRAWING}br":
        return "\n"
    if element.get("type") == "slidenum":
        # PowerPoint fills in the slide's own number.
        return ""
    return joined(_pieces(element))


def _lines(element: Element) -> Iterator[str]:
    """Each paragraph and each table row, in the order they are stored, without the footers.

    This walks the XML because python-pptx leaves out every text box that holds an equation.
    """
    for child in element:
        if child.tag == f"{_DRAWING}p":
            yield _text(child)
        elif child.tag == f"{_DRAWING}tr":
            yield "\t".join(" ".join(_lines(cell)) for cell in child)
        # A footer repeats on every slide, and would make a slide of pictures look readable.
        elif _job(child) not in _FOOTERS:
            yield from _lines(child)


def _boxes(slide: Element, *kinds: str) -> Iterator[str]:
    """The text of each box that has one of these jobs on the slide."""
    for box in slide.iter(f"{_SLIDE}sp"):
        if _job(box) in kinds:
            yield "\n".join(_lines(box)).strip()


def _read_slide(number: int, slide: Slide) -> tuple[str, str]:
    root = _parse(slide.part)
    lines = list(_lines(root))
    for link in slide.part.rels.values():
        # SmartArt keeps its words in a file of its own.
        if link.reltype.endswith("/diagramData") and not link.is_external:
            lines += _lines(_parse(link.target_part))
    if slide.has_notes_slide:
        notes = "\n".join(_boxes(_parse(slide.notes_slide.part), "body"))
        lines += ["", "Speaker notes:", notes] if notes else []

    hidden = " (hidden)" if root.get("show") in {"0", "false"} else ""
    title = " ".join(next(filter(None, _boxes(root, "title", "ctrTitle")), "").split())
    return f"Slide {number}{hidden}{title and ': '}{title}", "\n".join(lines)


def read_powerpoint(content: bytes) -> list[tuple[str, str]]:
    """The heading and the text of each slide, in order."""
    if content.startswith(_OLD_FORMAT) and _LOCKED_MARK in content:
        raise LockedError
    with zipfile.ZipFile(io.BytesIO(content)) as packed:
        if sum(item.file_size for item in packed.infolist()) > MAX_UNPACKED:
            raise ValueError("it unpacks to too much")
    slides = Presentation(io.BytesIO(content)).slides
    return [_read_slide(number, slide) for number, slide in enumerate(slides, start=1)]


if __name__ == "__main__":
    serve(read_powerpoint)
