import json
from pathlib import Path

import pytest

from anki_bridge.compiler import compile_html

FIXTURES = Path(__file__).parent / "fixtures" / "compiler"
CASES = sorted(p.stem for p in FIXTURES.glob("*.html"))


@pytest.mark.parametrize("case", CASES)
def test_golden(case):
    html = (FIXTURES / f"{case}.html").read_text()
    expected = json.loads((FIXTURES / f"{case}.json").read_text())
    side = "back" if "back" in case else "front"
    # Convention: an optional sidecar "<case>.css" file supplies the `css`
    # argument (the card template stylesheet). Absent -> css="" (no hiding).
    css_path = FIXTURES / f"{case}.css"
    css = css_path.read_text() if css_path.exists() else ""
    assert compile_html(html, side=side, css=css) == expected


def test_never_raises_on_garbage():
    # degradation ladder: worst case is a text or unsupported node, never an exception
    for garbage in ["<div><", "<script>alert(1)</script>", "\x00\x01", "<table><tr><td>x"]:
        nodes = compile_html(garbage, side="front")
        assert isinstance(nodes, list)
