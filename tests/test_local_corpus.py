import json
from pathlib import Path

import pytest

from anki.collection import Collection
from anki.import_export_pb2 import ImportAnkiPackageOptions, ImportAnkiPackageRequest

from anki_bridge.compiler import compile_html

LOCAL = Path(__file__).parent / "fixtures" / "local"
APKGS = sorted(LOCAL.glob("*.apkg"))


@pytest.mark.parametrize("apkg", APKGS, ids=lambda p: p.name)
def test_local_apkg_compiles(apkg, tmp_path):
    """Import a personal .apkg, render EVERY card both sides, assert the
    compiler never raises and never returns an empty node list for a
    non-empty side. Writes a report to build/ for the gallery eyeball pass."""
    col = Collection(str(tmp_path / "local.anki2"))
    col.import_anki_package(
        ImportAnkiPackageRequest(package_path=str(apkg), options=ImportAnkiPackageOptions())
    )
    report = []
    for cid in col.find_cards(""):
        card = col.get_card(cid)
        out = card.render_output()
        for side, html in (("front", out.question_text), ("back", out.answer_text)):
            nodes = compile_html(html, side=side)
            assert isinstance(nodes, list)
            if html.strip():
                assert nodes, f"card {cid} {side}: non-empty html compiled to nothing"
            report.append({"card": cid, "side": side, "nodes": nodes})
    build = Path(__file__).parent.parent / "build"
    build.mkdir(exist_ok=True)
    (build / f"corpus-{apkg.stem}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    col.close()


def test_placeholder_when_no_local_fixtures():
    if not APKGS:
        pytest.skip("no local .apkg fixtures present (expected on CI)")
