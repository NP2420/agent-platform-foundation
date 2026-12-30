"""Builds small PowerPoint files, so that no test needs a file somebody else made."""

import io

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.presentation import Presentation as Deck
from pptx.slide import NotesSlide, Slide

_NAMES = " ".join(
    f'xmlns:{short}="http://schemas.{long}"'
    for short, long in {
        "a": "openxmlformats.org/drawingml/2006/main",
        "a14": "microsoft.com/office/drawing/2010/main",
        "dgm": "openxmlformats.org/drawingml/2006/diagram",
        "m": "openxmlformats.org/officeDocument/2006/math",
        "mc": "openxmlformats.org/markup-compatibility/2006",
        "p": "openxmlformats.org/presentationml/2006/main",
    }.items()
)


def new_deck() -> Deck:
    return Presentation()


def add_slide(deck: Deck, title: str, body: str = "") -> Slide:
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    box = slide.shapes.title
    assert box is not None
    box.text_frame.text = title  # pyright: ignore[reportUnknownMemberType]
    slide.placeholders[1].text_frame.text = body  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
    return slide


def deck_bytes(deck: Deck) -> bytes:
    file = io.BytesIO()
    deck.save(file)
    return file.getvalue()


def add_equation(slide: Slide, before: str, math: str) -> None:
    """A text box with an equation, stored the way PowerPoint does: twice, once as a picture."""

    def box(content: str) -> str:
        return (
            '<p:sp><p:nvSpPr><p:cNvPr id="9" name="Box"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
            f"<p:txBody><a:bodyPr/><a:p>{content}</a:p></p:txBody></p:sp>"
        )

    words = f"<a:r><a:t>{before}</a:t></a:r>"
    equation = f"<a14:m><m:oMath>{math}</m:oMath></a14:m>"
    slide.shapes.element.append(  # pyright: ignore[reportUnknownMemberType]
        parse_xml(
            f'<mc:AlternateContent {_NAMES}><mc:Choice Requires="a14">{box(words + equation)}'
            f"</mc:Choice><mc:Fallback>{box('<a:r><a:t>old</a:t></a:r>')}</mc:Fallback>"
            "</mc:AlternateContent>"
        )
    )


def add_smart_art(deck: Deck, slide: Slide, *words: str) -> None:
    points = "".join(
        f"<dgm:pt><dgm:t><a:p><a:r><a:t>{w}</a:t></a:r></a:p></dgm:t></dgm:pt>" for w in words
    )
    xml = f"<dgm:dataModel {_NAMES}><dgm:ptLst>{points}</dgm:ptLst></dgm:dataModel>"
    kind = "application/vnd.openxmlformats-officedocument.drawingml.diagramData+xml"
    part = Part(PackURI("/ppt/diagrams/data1.xml"), kind, deck.part.package, xml.encode())
    slide.part.relate_to(part, RELATIONSHIP_TYPE.DIAGRAM_DATA)


def add_box(slide: Slide | NotesSlide, kind: str, content: str) -> None:
    """A box with one job on the slide, such as "ftr" for the footer, holding this XML."""
    slide.shapes.element.append(  # pyright: ignore[reportUnknownMemberType]
        parse_xml(
            f'<p:sp {_NAMES}><p:nvSpPr><p:cNvPr id="8" name="Box"/><p:cNvSpPr/><p:nvPr>'
            f'<p:ph type="{kind}"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/>{content}'
            "</p:txBody></p:sp>"
        )
    )
