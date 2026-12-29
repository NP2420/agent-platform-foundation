"""Writes an equation from a PowerPoint file as one line of text."""

import re
from collections.abc import Callable, Iterable
from unicodedata import normalize
from xml.etree.ElementTree import Element

MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
# One number, or one word that may carry a hat or a bar.
_SINGLE = re.compile(r"\d+(?:\.\d+)?|(?:[^\W\d_][\u0300-\u036f]*)+")
# A letter or number, with any hat, bar, or arrow over it.
_ENDS_IN_ONE = re.compile(r"[^\W_][\u0300-\u036f\u20d0-\u20f0]*\Z")
_BRACES = {"\u23de", "\u23df"}
_OFF = {"0", "off", "false"}


def joined(pieces: Iterable[tuple[str, bool]]) -> str:
    """The pieces in a row. True marks one that isn't ordinary text, such as a fraction.

    That kind is kept apart from a letter or number beside it, or 2 and a half would read 21/2.
    """
    line, after = "", False
    for text, special in pieces:
        if not text:
            continue
        # "1/2(a+b)" would look like one over all of it.
        begins = text[0].isalnum() or (after and text[0] in "(√")
        touching = begins and _ENDS_IN_ONE.search(line)
        line += " " + text if touching and (special or after) else text
        after = special
    return line


def grouped(text: str) -> str:
    """In brackets, unless it's a single number or name."""
    return text if _SINGLE.fullmatch(text) else f"({text})"


def _part(element: Element, name: str) -> str:
    part = element.find(f"{MATH}{name}")
    return "" if part is None else equation_text(part).strip()


def _setting(element: Element, name: str, otherwise: str = "") -> str:
    """One of the equation's settings. An empty character means "show nothing"."""
    found = element.find(f"{element.tag}Pr/{MATH}{name}")
    return otherwise if found is None else found.get(f"{MATH}val", "")


def _is_on(element: Element, name: str) -> bool:
    return _setting(element, name, "0") not in _OFF


def _scripts(element: Element) -> str:
    """What is written below and above, as in x_i^2."""
    below = "" if _is_on(element, "subHide") else _part(element, "sub")
    above = "" if _is_on(element, "supHide") else _part(element, "sup")
    return (f"_{grouped(below)}" if below else "") + (f"^{grouped(above)}" if above else "")


def _fraction(element: Element) -> str:
    above, below = _part(element, "num"), _part(element, "den")
    if _setting(element, "type") == "noBar":
        # "n choose k" is written like a fraction, but doesn't divide.
        return f"({above} over {below})"
    return f"{grouped(above)}/{grouped(below)}"


def _scripted(element: Element) -> str:
    return grouped(_part(element, "e")) + _scripts(element)


def _scripts_first(element: Element) -> str:
    return f"({_scripts(element)} {_part(element, 'e')})"


def _root(element: Element) -> str:
    inside = grouped(_part(element, "e"))
    degree = "" if _is_on(element, "degHide") else _part(element, "deg")
    # "3√x" would read as three times the root.
    return f"{inside}^(1/{grouped(degree)})" if degree else f"√{inside}"


def _sum(element: Element) -> str:
    return f"{_setting(element, 'chr', '∫')}{_scripts(element)} {_part(element, 'e')}"


def _limit_below(element: Element) -> str:
    base, below = _part(element, "e"), _part(element, "lim")
    if base.replace(" ", "").isalpha():
        # As in "min_x" and "arg min_x".
        return f"{base}_{grouped(below)}"
    return f"{base} [below: {below}]"


def _limit_above(element: Element) -> str:
    # Not "^", which would make a label look like a power.
    return f"{_part(element, 'e')} [above: {_part(element, 'lim')}]"


def _spanned(element: Element) -> str:
    """Something with a brace along it, or an arrow with words on it."""
    sign, inside = _setting(element, "chr", "\u23df"), _part(element, "e")
    return grouped(inside) if sign in _BRACES else f"{sign}[{inside}]"


def _function(element: Element) -> str:
    return f"{_part(element, 'fName')} {_part(element, 'e')}"


def _marked(element: Element, mark: str) -> str:
    # The mark comes after the letter it's drawn over, and the two become one where they can.
    inside = _part(element, "e")
    return normalize("NFC", (inside if len(inside) == 1 else f"({inside})") + mark)


def _accent(element: Element) -> str:
    return _marked(element, _setting(element, "chr", "\u0302"))


def _bar(element: Element) -> str:
    return _marked(element, "\u0305" if _setting(element, "pos") == "top" else "\u0332")


def _brackets(element: Element) -> str:
    inside = _setting(element, "sepChr", "|").join(map(equation_text, element.findall(f"{MATH}e")))
    return _setting(element, "begChr", "(") + inside + _setting(element, "endChr", ")")


def _matrix(element: Element) -> str:
    # The box is what PowerPoint shows in an empty cell.
    rows = ([equation_text(cell) or "□" for cell in row] for row in element.findall(f"{MATH}mr"))
    return "; ".join(map(", ".join, rows))


def _stack(element: Element) -> str:
    return "; ".join(map(equation_text, element.findall(f"{MATH}e")))


def _lines(element: Element) -> str:
    return "; ".join(map(equation_text, element.findall(f"{MATH}oMath")))


def _hidden(element: Element) -> str:
    """Something that only takes up room, unless it's set to be shown."""
    return _part(element, "e") if _setting(element, "show", "1") not in _OFF else " "


def _boxed(element: Element) -> str:
    strikes = ("strikeH", "strikeV", "strikeBLTR", "strikeTLBR")
    inside = _part(element, "e")
    return f"[crossed out: {inside}]" if any(_is_on(element, s) for s in strikes) else inside


_WRITERS: dict[str, Callable[[Element], str]] = {
    "acc": _accent,
    "bar": _bar,
    "borderBox": _boxed,
    "d": _brackets,
    "eqArr": _stack,
    "f": _fraction,
    "func": _function,
    "groupChr": _spanned,
    "limLow": _limit_below,
    "limUpp": _limit_above,
    "m": _matrix,
    "nary": _sum,
    "oMathPara": _lines,
    "phant": _hidden,
    "rad": _root,
    "sPre": _scripts_first,
    "sSub": _scripted,
    "sSubSup": _scripted,
    "sSup": _scripted,
}


def equation_text(element: Element) -> str:
    """The equation in one line. Dropping its structure would make 12 out of a half."""
    kind = element.tag.removeprefix(MATH)
    if kind == "t":
        return element.text or ""
    if kind.endswith("}br"):
        return " "
    if writer := _WRITERS.get(kind):
        return writer(element)
    return joined((equation_text(child), child.tag != f"{MATH}r") for child in element)
