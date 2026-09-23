"""Innehållskontroll för content/: fångar utfyllnad, trasiga mallreferenser och påhittade lagrum.
Lagrum som inte finns i ALLOWED måste stå på samma rad som "[kontrollera]"."""
import re
from pathlib import Path

from diarium.katalog import LAGRUM

C = Path(__file__).resolve().parents[1] / "src" / "diarium" / "content"
ALLOWED = {  # från systemdesignen + LAGRUM; utöka bara efter juristgranskning
    "2 kap. 3 a §", "5 kap. 1 §", "5 kap. 2 §", "5 kap. 5 §", "6 kap. 1 b §", "6 kap. 3 §",
    "6 kap. 7 §", "6 kap. 8 §", "6 kap. 11 §", "6 kap. 10 §", "13 kap. 2 §", "19 kap. 1 §",
    "19 kap. 1 a §", "23 kap. 1 §", "23 kap. 2 §", "29 kap. 15 §", "29 kap. 16 a §",
    "29 kap. 16 b §", "29 kap. 16 c §", "29 kap. 16 d §", "29 kap. 16 e §", "29 kap. 16 f §",
}
KORT = {k.split(" st")[0] for k in LAGRUM} | {"OSL 5:5", "OSL 13:2", "OSL 6:1 b", "OSL 23:2", "OSL 23:1"}
FYLLRUBRIKER = {"slut", "done", "klart", "avslutad", "avslut", "slutsats", "avslutande tanke",
                 "tips", "kontakt", "mer om sekretess", "mer om överklagande", "mer om efterforskningsförbud"}
REF = re.compile(r"\b\d+ kap\. \d+(?: [a-f])? §")
KORTREF = re.compile(r"\bOSL \d+:\d+(?: ?[a-f])?\b")


def files(*dirs):
    return [p for d in dirs for p in sorted((C / d).glob("*.md"))] if C.exists() else []


def test_inga_upprepade_rubriker_eller_skrap():
    fel = []
    for p in files("uppdrag", "mallar", "handbok", "externa", "dokument", "wiki"):
        t = p.read_text(encoding="utf-8")
        h2 = re.findall(r"^## (.+)$", t, re.M)
        dup = {h for h in h2 if h2.count(h) > 1}
        if dup:
            fel.append(f"{p.name}: upprepade rubriker {sorted(dup)}")
        fyll = {h for h in h2 if h.strip().lower() in FYLLRUBRIKER}
        if fyll:
            fel.append(f"{p.name}: utfyllnadsrubriker {sorted(fyll)}")
        if len(h2) > 14:
            fel.append(f"{p.name}: {len(h2)} H2-rubriker (max 14) – slå ihop")
        if "\\n" in t:
            fel.append(f"{p.name}: bokstavligt \\n")
    assert not fel, "\n".join(fel)


def test_mallreferenser_finns():
    ids = {p.stem for p in files("mallar")}
    fel = []
    for p in files("uppdrag", "handbok"):
        t = p.read_text(encoding="utf-8")
        m = re.search(r"^## Mallar\n(.*?)(?=^## |\Z)", t, re.M | re.S)
        for ref in re.findall(r"^- `?([a-z0-9_]+)`?", m.group(1), re.M) if m else []:
            if ref not in ids:
                fel.append(f"{p.name}: okänd mall {ref}")
    assert not fel, "\n".join(fel)


def test_lagrum_ar_kanda_eller_markerade():
    fel = []
    for p in files("uppdrag", "mallar", "handbok", "externa", "dokument"):
        for n, rad in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "[kontrollera]" in rad:
                continue
            for r in REF.findall(rad):
                if r not in ALLOWED:
                    fel.append(f"{p.name}:{n}: {r}")
            for r in KORTREF.findall(rad):
                if r not in KORT:
                    fel.append(f"{p.name}:{n}: {r}")
    assert not fel, "okända lagrum (lägg till [kontrollera] eller rätta):\n" + "\n".join(fel)


UPPDRAG_H2 = ["Syfte", "När", "Verktyg i ordning", "Regler", "Specialfall", "Mallar", "Taggar",
              "Rätt och fel", "Stoppa och eskalera", "Lagstöd"]


def _sektion(t, rubrik):
    m = re.search(rf"^## {re.escape(rubrik)}\n(.*?)(?=^## |\Z)", t, re.M | re.S)
    return m.group(1) if m else ""


def test_uppdrag_har_fast_struktur():
    fel = []
    for p in files("uppdrag"):
        t = p.read_text(encoding="utf-8")
        h2 = re.findall(r"^## (.+)$", t, re.M)
        if h2 != UPPDRAG_H2:
            fel.append(f"{p.name}: rubriker {h2} ska vara exakt {UPPDRAG_H2}")
            continue
        par = len(re.findall(r"^- \*\*Rätt", _sektion(t, "Rätt och fel"), re.M))
        spec = len(re.findall(r"^- ", _sektion(t, "Specialfall"), re.M))
        if par < 6:
            fel.append(f"{p.name}: {par} Rätt/Fel-par (minst 6, format '- **Rätt:** ... / - **Fel:** ...')")
        if spec < 5:
            fel.append(f"{p.name}: {spec} specialfall (minst 5)")
    assert not fel, "\n".join(fel)
