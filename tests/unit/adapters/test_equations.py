from xml.etree import ElementTree

import pytest

from agent_platform.adapters.equations import equation_text

NAME = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


def r(text: str) -> str:
    return f"<m:r><m:t>{text}</m:t></m:r>"


def tag(name: str, *parts: str) -> str:
    return f"<m:{name}>{''.join(parts)}</m:{name}>"


def e(*parts: str) -> str:
    return tag("e", *parts)


def power(base: str, above: str) -> str:
    return tag("sSup", e(r(base)), tag("sup", r(above)))


HALF = tag("f", tag("num", r("1")), tag("den", r("2")))

CHOOSE = tag("f", tag("fPr", '<m:type m:val="noBar"/>'), tag("num", r("n")), tag("den", r("k")))
ARROW = tag("groupChr", tag("groupChrPr", '<m:chr m:val="→"/>'), e(r("d")))
X_HAT = tag("acc", e(r("x")))
CROSSED = "[crossed out: 5]"


@pytest.mark.parametrize(
    ("xml", "text"),
    [
        (r("L=x"), "L=x"),
        (r("x=") + HALF, "x=1/2"),
        (tag("f", tag("num", r("a+b")), tag("den", r("2.5"))), "(a+b)/2.5"),
        (tag("sSup", e(r("10")), tag("sup", r("3"))), "10^3"),
        (tag("sSup", e(r("e")), tag("sup", r("-x"))), "e^(-x)"),
        (tag("sSup", e(HALF), tag("sup", r("2"))), "(1/2)^2"),
        (tag("sSub", e(r("w")), tag("sub", r("0"))), "w_0"),
        (tag("sSubSup", e(r("x")), tag("sub", r("i")), tag("sup", r("2"))), "x_i^2"),
        (tag("rad", tag("deg"), e(r("2"))), "√2"),
        (tag("rad", tag("deg", r("3")), e(r("a+b"))), "(a+b)^(1/3)"),
        (tag("d", e(r("a")), e(r("b"))), "(a|b)"),
        (
            tag("d", tag("dPr", '<m:begChr m:val="["/>', '<m:endChr m:val=""/>'), e(r("0,1"))),
            "[0,1",
        ),
        (
            tag(
                "nary",
                tag("naryPr", '<m:chr m:val="∑"/>'),
                tag("sub", r("i=1")),
                tag("sup", r("n")),
                e(r("x")),
            ),
            "∑_(i=1)^n x",
        ),
        (tag("nary", tag("sub"), tag("sup"), e(r("x"))), "∫ x"),
        (tag("limLow", e(r("min")), tag("lim", r("w"))) + r("L"), "min_w L"),
        (tag("func", tag("fName", r("log")), e(r("p"))), "log p"),
        (tag("m", *(tag("mr", e(r(a)), e(r(b))) for a, b in ("10", "01"))), "1, 0; 0, 1"),
        (tag("eqArr", e(r("x=1")), e(r("y=2"))), "x=1; y=2"),
        # Parts side by side never run together into another number.
        (r("2") + HALF, "2 1/2"),
        (HALF + r("3"), "1/2 3"),
        (HALF + r("x"), "1/2 x"),
        (HALF + HALF, "1/2 1/2"),
        (power("x", "2") + r("3"), "x^2 3"),
        (power("x", "2") + r("+3"), "x^2+3"),
        (r("2") + power("10", "3"), "2 10^3"),
        (tag("sSub", e(r("x")), tag("sub", r("1"))) + r("2"), "x_1 2"),
        (tag("rad", tag("deg"), e(r("2"))) + r("3"), "√2 3"),
        (r("1") + r("2"), "12"),
        (r("1") + '<a:br xmlns:a="a"/>' + r("2"), "1 2"),
        # Brackets wherever the reach of a power or a line would be unclear.
        (power("2x", "2"), "(2x)^2"),
        (power("1.2.3", "2"), "(1.2.3)^2"),
        (tag("sSup", e(r("x"), HALF), tag("sup", r("2"))), "(x 1/2)^2"),
        (tag("f", tag("num", r("1")), tag("den", r("2x"))), "1/(2x)"),
        (tag("rad", tag("deg", r("n+1")), e(r("x"))), "x^(1/(n+1))"),
        # Marks, and what is hidden or crossed out.
        (r("y-") + tag("acc", e(r("y"))), "y-ŷ"),
        (tag("acc", tag("accPr", '<m:chr m:val="\u0303"/>'), e(r("n"))), "ñ"),
        (tag("bar", tag("barPr", '<m:pos m:val="top"/>'), e(r("x"))), "x\u0305"),
        (tag("bar", e(r("ab"))), "(ab)\u0332"),
        (r("x=") + tag("phant", tag("phantPr", '<m:show m:val="0"/>'), e(r("5"))) + r("7"), "x= 7"),
        (tag("phant", e(r("5"))), "5"),
        (tag("borderBox", tag("borderBoxPr", "<m:strikeH m:val='1'/>"), e(r("5"))), CROSSED),
        (tag("borderBox", e(r("5"))), "5"),
        (
            tag("rad", tag("radPr", '<m:degHide m:val="1"/>'), tag("deg", r("3")), e(r("2"))),
            "√2",
        ),
        (
            tag("nary", tag("naryPr", '<m:subHide m:val="on"/>'), tag("sub", r("9")), e(r("x"))),
            "∫ x",
        ),
        (r("2") + tag("sPre", tag("sub", r("6")), tag("sup", r("14")), e(r("C"))), "2(_6^14 C)"),
        (tag("d", e(CHOOSE)), "((n over k))"),
        (CHOOSE + r("+1"), "(n over k)+1"),
        (tag("limUpp", e(r("x")), tag("lim", r("2"))), "x [above: 2]"),
        (tag("limLow", e(tag("groupChr", e(r("a+b")))), tag("lim", r("n"))), "(a+b) [below: n]"),
        (r("X") + ARROW + r("Y"), "X→[d]Y"),
        (tag("f", tag("num", r("1")), tag("den", X_HAT)) + r("y"), "1/x\u0302 y"),
        (HALF + tag("d", e(r("a+b"))), "1/2 (a+b)"),
        (tag("oMathPara", tag("oMath", r("a=b")), tag("oMath", r("-c=d"))), "a=b; -c=d"),
        (tag("m", tag("mr", e(), e(r("2"))), tag("mr", e(r("3")), e())), "□, 2; 3, □"),
    ],
)
def test_an_equation_keeps_its_meaning_on_one_line(xml: str, text: str) -> None:
    equation = ElementTree.fromstring(f"<m:oMath {NAME}>{xml}</m:oMath>")  # noqa: S314

    assert equation_text(equation) == text
