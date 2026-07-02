"""HTML -> render nodes. Pure module: no pylib imports, no I/O.

Degradation ladder, per element:
  1. known tag        -> mapped node / style run
  2. unknown textual  -> descend into children (keeps the text)
  3. unrenderable     -> {"t": "unsupported", "kind": tag}
Never raises on any input; worst case is a text node of the flattened content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote

from lxml import etree, html as lxml_html

# tags whose content cannot be meaningfully flattened to text
_UNSUPPORTED = {"video", "audio", "object", "embed", "iframe", "canvas", "svg", "applet"}
# tags dropped entirely, including content
_DROPPED = {"script", "style", "head", "title"}
# block-level tags that force a new text node
_BLOCK = {"div", "p", "li", "ul", "ol", "table", "tr", "blockquote", "section", "article", "center"}

_STYLE_TAGS = {
    "b": "b", "strong": "b",
    "i": "i", "em": "i",
    "code": "mono", "pre": "mono", "tt": "mono", "kbd": "mono",
    "s": "strike", "del": "strike", "strike": "strike",
    "small": "small", "sub": "small", "sup": "small",
}


@dataclass
class _Ctx:
    side: str
    nodes: list[dict] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)

    def flush_text(self) -> None:
        runs = [r for r in self.runs if r["s"]]
        if runs and any(r["s"].strip() for r in runs):
            self.nodes.append({"t": "text", "runs": _merge_runs(runs)})
        self.runs = []

    def add_run(self, text: str, styles: frozenset[str]) -> None:
        if not text:
            return
        run: dict = {"s": text}
        for s in sorted(styles):
            run[s] = True
        self.runs.append(run)


def _merge_runs(runs: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for r in runs:
        if merged and {k: v for k, v in merged[-1].items() if k != "s"} == {
            k: v for k, v in r.items() if k != "s"
        }:
            merged[-1]["s"] += r["s"]
        else:
            merged.append(dict(r))
    return merged


def _clean_ws(text: str) -> str:
    # collapse html whitespace like a browser: internal runs -> single space,
    # and a leading/trailing space is preserved (it separates adjacent inline
    # runs, e.g. "capital of " + "France"). All-whitespace -> single space.
    if not text:
        return ""
    if not text.strip():
        return " "
    collapsed = " ".join(text.split())
    if text[0].isspace():
        collapsed = " " + collapsed
    if text[-1].isspace():
        collapsed = collapsed + " "
    return collapsed


def _walk(el, ctx: _Ctx, styles: frozenset[str]) -> None:
    tag = el.tag if isinstance(el.tag, str) else None  # comments/PIs -> None

    if tag in _DROPPED:
        return

    if tag in _UNSUPPORTED:
        ctx.flush_text()
        ctx.nodes.append({"t": "unsupported", "kind": tag})
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
        return

    if tag == "img":
        ctx.flush_text()
        node: dict = {"t": "image", "src": "/v1/media/" + quote(el.get("src", ""))}
        for attr, key in (("width", "w"), ("height", "h")):
            val = el.get(attr, "")
            if val.isdigit():
                node[key] = int(val)
        ctx.nodes.append(node)
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
        return

    if tag == "hr":
        ctx.flush_text()
        ctx.nodes.append({"t": "rule"})
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
        return

    if tag == "br":
        ctx.add_run("\n", frozenset())
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
        return

    if tag == "span" and "cloze" in (el.get("class") or "").split():
        ctx.flush_text()
        if ctx.side == "front":
            node = {"t": "cloze", "state": "hidden"}
            hint = el.text or ""
            if hint not in ("[...]", "[…]", "") and hint.startswith("[") and hint.endswith("]"):
                node["hint"] = hint[1:-1]
        else:
            node = {"t": "cloze", "state": "revealed", "text": _clean_ws(el.text_content())}
        ctx.nodes.append(node)
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
        return

    child_styles = styles | {_STYLE_TAGS[tag]} if tag in _STYLE_TAGS else styles
    is_block = tag in _BLOCK
    if is_block:
        ctx.flush_text()
        if tag == "li":
            ctx.add_run("• ", frozenset())

    if el.text:
        ctx.add_run(_clean_ws(el.text), child_styles)
    for child in el:
        _walk(child, ctx, child_styles)

    if is_block:
        ctx.flush_text()
    if el.tail:
        ctx.add_run(_clean_ws(el.tail), styles)


def compile_html(html: str, side: str) -> list[dict]:
    if not html or not html.strip():
        return []
    try:
        root = lxml_html.fragment_fromstring(html, create_parent="anki-root")
    except (etree.ParserError, ValueError):
        text = " ".join(html.split())
        return [{"t": "text", "runs": [{"s": text}]}] if text.strip() else []
    ctx = _Ctx(side=side)
    _walk(root, ctx, frozenset())
    ctx.flush_text()
    return ctx.nodes
