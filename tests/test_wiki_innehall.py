"""Gate (senior): lagwikins innehåll går att spåra till lagkällorna. Rör inte filen."""
import json
import re
from pathlib import Path

import pytest

from diarium.katalog import LAGRUM, las_frontmatter

ROT = Path(__file__).resolve().parents[1]
WIKI = ROT / "src/diarium/content/wiki"
SIDOR = sorted(WIKI.glob("*.md"))
FALT = ("id", "titel", "grupp", "lagrum", "kalla_fil", "kalla_url", "senast_granskad", "relaterade")


def las(p):
    fm, text = las_frontmatter(p.read_text(encoding="utf-8"))
    return fm, text


def kapitel(kalla, kap):
    """Texten i kapitel kap: från rubriken "N kap." (radstart eller filens titel) till nästa kapitelrubrik."""
    if f" {kap} kap." in kalla[:400]:
        return kalla
    m = re.search(rf"(?m)^{kap} kap\.", kalla)
    if not m:
        return ""
    nasta = re.search(r"(?m)^\d+ kap\. [A-ZÅÄÖ]", kalla[m.end():])
    return kalla[m.start():m.end() + (nasta.start() if nasta else len(kalla))]


def test_det_finns_sidor():
    assert len(SIDOR) >= 6


@pytest.mark.parametrize("p", SIDOR, ids=lambda p: p.stem)
def test_framsida_och_forbehall(p):
    fm, text = las(p)
    for f in FALT:
        assert f in fm, f
    assert fm["id"] == p.stem
    for f in ("lagrum", "kalla_fil", "relaterade"):
        assert isinstance(json.loads(fm[f]), list), f
    for k in json.loads(fm["kalla_fil"]):
        assert (ROT / k).is_file(), k
    assert fm["kalla_url"].startswith("https://")
    assert text.count("\n# ") + text.startswith("# ") == 1, "exakt en h1"
    assert "Den är inte juridisk rådgivning. Lagtexten gäller alltid." in text


@pytest.mark.parametrize("p", SIDOR, ids=lambda p: p.stem)
def test_varje_paragrafhanvisning_finns_i_kallan(p):
    """Varje "N kap. M §" ska finnas i en angiven källa, eller stå på en rad med [kontrollera]."""
    fm, text = las(p)
    kallor = [(ROT / k).read_text(encoding="utf-8") for k in json.loads(fm["kalla_fil"])]
    platt = [" ".join(k.split()) for k in kallor]
    fel = []
    for rad in text.splitlines():
        if "[kontrollera" in rad:
            continue
        for kap, par in re.findall(r"(\d+) kap\. (\d+(?: [a-z])?) §", rad):
            ok = any(f"{kap} kap. {par} §" in pl for pl in platt) or any(
                re.search(rf"(?m)^{par} §", kapitel(k, kap)) for k in kallor)
            if not ok:
                fel.append(f"{kap} kap. {par} §")
        for art in re.findall(r"[Aa]rtikel (\d+)", rad):
            if not any(re.search(rf"(?m)^Artikel {art}\b", k) or re.search(rf"[Aa]rtikel {art}\b", pl)
                       for k, pl in zip(kallor, platt)):
                fel.append(f"artikel {art}")
    assert not fel, f"{p.stem}: saknas i källan {sorted(set(fel))}"


@pytest.mark.parametrize("p", SIDOR, ids=lambda p: p.stem)
def test_ankare_for_varje_lagrum(p):
    fm, text = las(p)
    for lr in json.loads(fm["lagrum"]):
        m = re.search(r":(\d+(?: [a-z]\b)?)", lr)
        if m:
            ankare = "p" + m.group(1).replace(" ", "")
            assert "{#" + ankare + "}" in text, f"{p.stem}: {lr} saknar rubrik med {{#{ankare}}}"


def test_varje_lagrum_i_katalogen_har_en_sida():
    listade = set()
    for p in SIDOR:
        listade |= {re.sub(r" st\.\d+$", "", lr) for lr in json.loads(las(p)[0]["lagrum"])}
    saknas = [k for k in LAGRUM if re.sub(r" st\.\d+$", "", k) not in listade]
    assert not saknas, saknas


def test_lankar_och_relaterade_pekar_pa_sidor_som_finns():
    ids = {p.stem for p in SIDOR}
    fel = []
    for p in SIDOR:
        fm, text = las(p)
        fel += [(p.stem, r) for r in json.loads(fm["relaterade"]) if r not in ids]
        fel += [(p.stem, lank) for lank in re.findall(r"\(/wiki/([a-z0-9-]+)", text) if lank not in ids]
    assert not fel, fel
