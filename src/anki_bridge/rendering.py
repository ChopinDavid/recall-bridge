"""Production render path: card side HTML -> render nodes.

Unlike ``compiler`` (a PURE module), this may import pylib. It wraps
``compile_html`` with the AV-marker handling every API caller needs, so the
corpus sweep and the live ``/queue`` route render identically.
"""

from __future__ import annotations

from anki.sound import strip_av_refs

from .compiler import compile_html


def compile_side(text: str, side: str, css: str = "") -> list[dict]:
    """Compile one card side, replacing rendered AV markers with a placeholder.

    ``render_output()`` leaves ``[anki:play:...]`` reference markers embedded in
    the text (the actual media lives in ``*_av_tags``). Those markers must never
    reach the phone as literal text, and audio must not silently vanish either.
    So we strip the markers before compiling and, if any were present, append a
    single explicit ``unsupported`` placeholder node.

    ``css`` is the card template stylesheet; ``display: none`` scaffolding it
    hides is dropped rather than rendered as visible text.
    """
    stripped = strip_av_refs(text)
    nodes = compile_html(stripped, side=side, css=css)
    if stripped != text:
        nodes.append({"t": "unsupported", "kind": "audio"})
    return nodes
