"""Builds small PDFs, so that no test needs a file somebody else made."""

from collections.abc import Sequence


def make_pdf(pages: Sequence[str], *, locked: bool = False) -> bytes:
    """A PDF with one page for each text. A line break starts a new line on the page."""
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for n, text in enumerate(pages):
        lines = " ".join(f"({line}) Tj T*" for line in text.splitlines())
        drawn = f"BT /F1 12 Tf 14 TL 72 700 Td {lines} ET".encode("latin-1")
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * n} 0 R "
            f"/Resources << /Font << /F1 3 0 R >> >> >>".encode(),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(drawn), drawn),
        ]
    trailer = f"/Size {len(objects) + 1} /Root 1 0 R"
    if locked:
        # Check values that no password matches.
        wrong = "00" * 32
        trailer += (
            f" /Encrypt << /Filter /Standard /V 1 /R 2 /P -4 /O <{wrong}> /U <{wrong}> >>"
            f" /ID [<{wrong}> <{wrong}>]"
        )

    built, places = b"%PDF-1.4\n", list[int]()
    for number, content in enumerate(objects, start=1):
        places.append(len(built))
        built += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    table = "".join(f"{place:010} 00000 n \n" for place in places)
    end = f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n<< {trailer} >>\n"
    return built + f"{end}startxref\n{len(built)}\n%%EOF\n".encode()
