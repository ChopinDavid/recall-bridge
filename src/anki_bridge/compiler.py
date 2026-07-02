"""HTML -> render nodes. Pure module: no pylib imports, no I/O.

Degradation ladder, per element:
  1. known tag        -> mapped node / style run
  2. unknown textual  -> descend into children (keeps the text)
  3. unrenderable     -> {"t": "unsupported", "kind": tag}
Never raises on any input; worst case is a text node of the flattened content.
"""

from __future__ import annotations

import re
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


_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
# a single declaration `display: none` (optionally `!important`). Matched
# per-declaration (not as a substring of the whole block) so that neither the
# property (`background-display`) nor the value (`none-ish`) can partial-match.
_DISPLAY_NONE_DECL = re.compile(r"^none(?:\s*!important)?$", re.IGNORECASE)


def _declares_display_none(decls: str) -> bool:
    """True iff the declaration block contains an exact `display: none`.

    Parses per-declaration: split on `;`, split each on the first `:`, and
    require property exactly `display` and value exactly `none` (both
    case-insensitive/trimmed), value optionally followed by `!important`.
    """
    for decl in decls.split(";"):
        prop, sep, value = decl.partition(":")
        if not sep:
            continue
        if prop.strip().lower() == "display" and _DISPLAY_NONE_DECL.match(value.strip()):
            return True
    return False


def _strip_at_rules(css: str) -> str:
    """Remove complete at-rule blocks (`@media`, `@supports`, `@keyframes`,
    `@font-face`, any `@...{...}` including nested braces) before rule
    extraction.

    Rules nested inside an at-rule apply only when a runtime condition holds
    (media query, feature support, animation frame), which we cannot evaluate,
    so honoring them unconditionally would OVER-hide. Dropping the whole block
    under-hides instead, which is the accepted, safe direction. A brace-depth
    scanner from each `@` handles arbitrary nesting; statement at-rules with no
    block (e.g. `@import ...;`) are left intact for the rule splitter to ignore.
    """
    out: list[str] = []
    i, n = 0, len(css)
    while i < n:
        ch = css[i]
        if ch == "@":
            # find the block's opening brace (if any before the next `;`).
            j = i + 1
            while j < n and css[j] not in "{;":
                j += 1
            if j < n and css[j] == "{":
                # skip the balanced block, tracking nested braces.
                depth = 0
                while j < n:
                    if css[j] == "{":
                        depth += 1
                    elif css[j] == "}":
                        depth -= 1
                        if depth == 0:
                            j += 1
                            break
                    j += 1
                i = j  # drop everything from `@` through the closing brace
                continue
            # statement at-rule (no block): drop just up to and incl. the `;`.
            if j < n:
                j += 1
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)
# simple selectors we honor: .class | #id | tag | tag.class
# (a single leading tag ident optionally followed by exactly one .class,
#  OR a bare .class / #id). Anything with combinators/attributes/pseudos is
#  rejected by not matching this pattern.
# NB: `tag#id` is intentionally NOT honored. Folding it to a bare-id match
# would drop the tag constraint and hide ANY element with that id (over-hide),
# so we treat `tag#id` as complex and skip it — only bare `#id` hides by id.
_SIMPLE_SELECTOR = re.compile(
    r"^(?:"
    r"(?P<tag>[A-Za-z][\w-]*)(?:(?P<tcls>\.[\w-]+))?"
    r"|(?P<cls>\.[\w-]+)"
    r"|(?P<id>#[\w-]+)"
    r")$"
)


@dataclass
class _Hidden:
    """Selectors (simple only) whose rule sets display:none."""

    tags: set[str] = field(default_factory=set)          # bare `tag`
    classes: set[str] = field(default_factory=set)       # `.class`
    ids: set[str] = field(default_factory=set)           # `#id`
    tag_classes: set[tuple[str, str]] = field(default_factory=set)  # `tag.class`

    def matches(self, tag: str | None, classes: list[str], el_id: str) -> bool:
        if tag is not None:
            if tag in self.tags:
                return True
            for c in classes:
                if (tag, c) in self.tag_classes:
                    return True
        if el_id and el_id in self.ids:
            return True
        return any(c in self.classes for c in classes)


def _parse_hidden_css(css: str) -> _Hidden:
    """PURE. Extract simple selectors whose declaration block hides content.

    Conservative by design (never-silently-drop principle): only selectors that
    a single tag/class/id/tag.class unambiguously identify are honored. Complex
    selectors (descendant/child/sibling/attribute/pseudo) are skipped entirely.
    """
    hidden = _Hidden()
    if not css or "display" not in css.lower():
        return hidden
    text = _CSS_COMMENT.sub("", css)
    # Strip at-rule blocks first: their nested rules are runtime-conditional
    # and honoring them unconditionally would over-hide (see _strip_at_rules).
    text = _strip_at_rules(text)
    # naive rule split: `selectors { decls }`. Good enough for card templates,
    # and any malformed remainder simply yields no matches.
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        decls, selectors = match.group(2), match.group(1)
        if not _declares_display_none(decls):
            continue
        for sel in selectors.split(","):
            m = _SIMPLE_SELECTOR.match(sel.strip())
            if not m:
                continue  # complex selector -> skip, hide nothing
            if m.group("cls"):
                hidden.classes.add(m.group("cls")[1:])
            elif m.group("id"):
                hidden.ids.add(m.group("id")[1:])
            elif m.group("tag"):
                tag = m.group("tag").lower()
                if m.group("tcls"):
                    hidden.tag_classes.add((tag, m.group("tcls")[1:]))
                else:
                    hidden.tags.add(tag)
    return hidden


def _is_inline_hidden(el) -> bool:
    return _declares_display_none(el.get("style") or "")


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


def _walk(el, ctx: _Ctx, styles: frozenset[str], hidden: _Hidden) -> None:
    tag = el.tag if isinstance(el.tag, str) else None  # comments/PIs -> None

    if tag in _DROPPED:
        return

    if tag is None:
        # HTML comment / processing instruction. A browser never renders its
        # body (card templates hide scaffolding like "REMOVE THIS" blocks in
        # comments), so drop the body but keep the tail text that follows it.
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
        return

    classes = (el.get("class") or "").split()
    el_id = el.get("id") or ""
    if hidden.matches(tag, classes, el_id) or _is_inline_hidden(el):
        # CSS-hidden: real Anki never paints it. Skip element and children,
        # emitting nothing. Tail text belongs to the parent flow, so keep it.
        if el.tail:
            ctx.add_run(_clean_ws(el.tail), styles)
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
        _walk(child, ctx, child_styles, hidden)

    if is_block:
        ctx.flush_text()
    if el.tail:
        ctx.add_run(_clean_ws(el.tail), styles)


def compile_html(html: str, side: str, css: str = "") -> list[dict]:
    if not html or not html.strip():
        return []
    hidden = _parse_hidden_css(css)
    try:
        root = lxml_html.fragment_fromstring(html, create_parent="anki-root")
    except (etree.ParserError, ValueError):
        text = " ".join(html.split())
        return [{"t": "text", "runs": [{"s": text}]}] if text.strip() else []
    ctx = _Ctx(side=side)
    _walk(root, ctx, frozenset(), hidden)
    ctx.flush_text()
    return ctx.nodes
