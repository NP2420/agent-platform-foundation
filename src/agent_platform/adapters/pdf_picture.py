"""Draws one page of a PDF. Run as a program, through page_reader, never in our own process."""

import sys
from typing import Any, cast

import pypdfium2  # pyright: ignore[reportMissingTypeStubs]
from PIL import Image

from agent_platform.adapters.worker import set_limits

# The longest side, in pixels: sharp on a large screen. A page's own size could be anything.
SIDE = 1_600


def draw(content: bytes, page: int) -> None:
    sheet = pypdfium2.PdfDocument(content)[page - 1]
    # The library has no types for these two calls.
    drawn = cast("Any", sheet).render(scale=SIDE / max(sheet.get_size()))
    picture = cast("Image.Image", drawn.to_pil())
    picture.save(sys.stdout.buffer, "PNG")


if __name__ == "__main__":
    set_limits()
    draw(sys.stdin.buffer.read(), int(sys.argv[1]))
