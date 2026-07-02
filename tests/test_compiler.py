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


def _text(nodes: list[dict]) -> str:
    """Flatten all text runs of the compiled nodes into a single string."""
    out = []
    for n in nodes:
        if n.get("t") == "text":
            out.extend(r["s"] for r in n["runs"])
    return "".join(out)


def _visible(html: str, css: str, needle: str = "SECRET") -> bool:
    return needle in _text(compile_html(html, side="front", css=css))


# --- never-over-hide: at-rules must not hide unconditionally --------------
# The rule-split must ignore rules *inside* at-rule blocks (@media/@supports/…),
# because their applicability depends on a runtime condition we cannot evaluate.
# Under-hiding inside at-rules is the accepted, safe direction.

def test_media_at_rule_does_not_hide():
    html = '<div class="foo">SECRET</div>'
    css = "@media screen { .foo { display: none } }"
    assert _visible(html, css)


def test_supports_at_rule_does_not_hide():
    html = '<div class="foo">SECRET</div>'
    css = "@supports (display: grid) { .foo { display: none } }"
    assert _visible(html, css)


# --- never-over-hide: exact display:none property/value matching ----------

def test_background_display_none_does_not_hide():
    html = '<div class="foo">SECRET</div>'
    css = ".foo { background-display: none }"
    assert _visible(html, css)


def test_display_none_ish_does_not_hide():
    html = '<div class="foo">SECRET</div>'
    css = ".foo { display: none-ish }"
    assert _visible(html, css)


# --- still hides where it genuinely should --------------------------------

def test_display_none_case_and_important_still_hides():
    html = '<div class="foo">SECRET</div>'
    css = ".foo { display: NONE !important }"
    assert not _visible(html, css)


def test_display_none_multi_declaration_still_hides():
    html = '<div class="foo">SECRET</div>'
    css = ".foo { color: red; display: none }"
    assert not _visible(html, css)


def test_at_rule_stripping_keeps_following_rules():
    # stripping the @media block must not eat the plain rule that follows it.
    html = '<div class="hidden">SECRET</div><div class="show">SHOWN</div>'
    css = "@media print { .show { display: none } } .hidden { display: none }"
    nodes = compile_html(html, side="front", css=css)
    text = _text(nodes)
    assert "SECRET" not in text  # plain .hidden rule still applied
    assert "SHOWN" in text       # .show only hidden under @media print


def test_tag_hash_id_is_skipped_as_complex():
    # `tag#id` is treated as a complex selector and skipped entirely (we do NOT
    # fold it to bare-id matching, which would over-hide any element with #id).
    # A bare `#id` still hides; a `tag#id` rule hides nothing.
    html = '<span id="x">SECRET</span>'
    css = "div#x { display: none }"
    assert _visible(html, css)  # tag#id skipped -> span not hidden
    # sanity: the conservative bare-id form still hides.
    assert not _visible('<span id="x">SECRET</span>', "#x { display: none }")
