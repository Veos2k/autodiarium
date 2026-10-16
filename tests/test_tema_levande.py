"""Ett tema med "levande": true rör sig på alla sidor, inte bara på inloggningssidan (Enhörning, användaren 2026-10-16).
De andra bildtemana står still på arbetssidorna, för att spara CPU (användaren 2026-10-11)."""
import json
import re
from pathlib import Path

import diarium
from test_ui_flows import env  # noqa: F401

TEMAN = json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))["teman"]


def test_bara_enhorning_ror_sig_overallt():
    assert [t["id"] for t in TEMAN if t.get("levande")] == ["enhorning"]


def test_levande_tema_har_den_rorliga_bilden_overallt(env):
    client, _ = env
    t = client.get("/tema.css?tema=enhorning").text.replace(" ", "")
    assert re.search(r"--bild:url\(/static/teman/enhorning\.svg\?v=[0-9a-f]{10}\)", t)
    t = client.get("/tema.css?tema=regnbage").text.replace(" ", "")
    assert re.search(r"--bild:url\(/tema-bild/regnbage\.svg\?v=[0-9a-f]{10}\)", t)
