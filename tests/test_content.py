"""Innehållskontroll för content/: fångar utfyllnad, trasiga mallreferenser och påhittade lagrum.
Lagrum som inte finns i ALLOWED måste stå i docs/juridik/kontrollista.md ("fil: lagrum"), så att en jurist kan
kontrollera dem. Texterna har inga anteckningar om det (användaren 2026-10-17)."""
import re
from pathlib import Path

from diarium.katalog import LAGRUM

C = Path(__file__).resolve().parents[1] / "src" / "diarium" / "content"
KONTROLLISTA = (Path(__file__).resolve().parents[1] / "docs" / "juridik" / "kontrollista.md").read_text(encoding="utf-8")
ALLOWED = {  # från systemdesignen + LAGRUM; utöka bara efter juristgranskning
    "2 kap. 3 a §", "5 kap. 1 §", "5 kap. 2 §", "5 kap. 5 §", "6 kap. 1 b §", "6 kap. 3 §",
    "6 kap. 7 §", "6 kap. 8 §", "6 kap. 11 §", "6 kap. 10 §", "13 kap. 2 §", "19 kap. 1 §",
    "19 kap. 1 a §", "23 kap. 1 §", "23 kap. 2 §", "29 kap. 15 §", "29 kap. 16 a §",
    "29 kap. 16 b §", "29 kap. 16 c §", "29 kap. 16 d §", "29 kap. 16 e §", "29 kap. 16 f §",
    "2 kap. 18 §", "2 kap. 19 §", "21 kap. 1 §", "21 kap. 3 §", "21 kap. 7 §", "23 kap. 3 §",
    "25 kap. 1 §", "39 kap. 1 §", "39 kap. 3 §", "29 kap. 13 §", "19 kap. 1 §", "6 kap. 10 a §",
    "2 kap. 1 §", "2 kap. 4 §", "2 kap. 9 §", "2 kap. 10 §", "2 kap. 12 §", "2 kap. 13 §", "43 §", "44 §", "45 §",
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
        if len(h2) > 14 and p.stem != "begrepp":  # ordlistan får ha en rubrik per ord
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
            for r in REF.findall(rad):
                if r not in ALLOWED and f"`{p.name}: {r}`" not in KONTROLLISTA:
                    fel.append(f"{p.name}:{n}: {r}")
            for r in KORTREF.findall(rad):
                if r not in KORT:
                    fel.append(f"{p.name}:{n}: {r}")
    assert not fel, "okända lagrum (lägg till i docs/juridik/kontrollista.md eller rätta):\n" + "\n".join(fel)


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

def test_mallar_har_frontmatter_och_variabler():
    """Templates must have front matter with id, kategori, taggar, variabler, nar_anvands.
    Every {{var}} in body must be listed in variabler and vice versa.
    No {{namn}} anywhere.
    Beslut templates must have {{beslutsfattare}}, {{delegationsbeslut_ref}}, {{besvarshanvisning}}."""
    fel = []
    for p in sorted((C / "mallar").glob("*.md")):
        t = p.read_text(encoding="utf-8")
        # Parse front matter (key: value pairs until ---)
        lines = t.split("\n")
        fm = {}
        body_start = 0
        for i, line in enumerate(lines):
            if line.strip() == "---":
                body_start = i + 1
                break
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip()
                # Handle JSON arrays
                if v.startswith("[") and v.endswith("]"):
                    try:
                        v = eval(v)
                    except:
                        pass
                fm[k] = v
        body = "\n".join(lines[body_start:])
        # Check required fields
        for field in ["id", "kategori", "taggar", "variabler", "nar_anvands"]:
            if field not in fm:
                fel.append(f"{p.name}: saknar front matter fält {field}")
        # Check id matches stem
        if fm.get("id") != p.stem:
            fel.append(f"{p.name}: id '{fm.get('id')}' matchar inte stem '{p.stem}'")
        # Check variabler
        varlist = fm.get("variabler", [])
        if isinstance(varlist, str):
            varlist = eval(varlist) if varlist.startswith("[") else []
        # Find all {{var}} in body
        body_vars = set(re.findall(r"\{\{\s*(\w+)\s*\}\}", body))
        # Check every {{var}} is in variabler
        for v in body_vars:
            if v not in varlist:
                fel.append(f"{p.name}: {{{{{v}}}}} i body men ej i variabler")
        # No {{namn}}
        if "{{namn}}" in t or "{ namn }" in t:
            fel.append(f"{p.name}: innehåller {{{{namn}}}} – använd {{sokande_eller_anonym}}")
        # Beslut templates
        if fm.get("kategori") == "beslut":
            for req in ["beslutsfattare", "delegationsbeslut_ref"]:
                if req not in body_vars:
                    fel.append(f"{p.name}: beslut-mall saknar {{{{{req}}}}}")
            if "besvarshanvisning" not in body_vars and "Överklaga" not in body and "överklaga" not in body:
                fel.append(f"{p.name}: beslut-mall saknar besvarshanvisning")
    assert not fel, "\n".join(fel)


KRAV_PER_KATEGORI = {  # substans som varje mall i kategorin måste innehålla
    "notis": ["{{lank}}"],
    "fragor": ["frivillig"],
    "gdpr": ["{{kontaktperson_dso}}"],
    "beslut": ["## Beslut", "## Skäl"],
}


def test_mallar_har_substans():
    fel = []
    for p in files("mallar"):
        fm, _, body = p.read_text(encoding="utf-8").partition("\n---\n")
        kat = re.search(r"^kategori: *(\S+)", fm, re.M).group(1)
        if kat == "beskrivning":
            continue
        ord_ = len(re.sub(r"\{\{\w+\}\}", "", body).split())
        if ord_ < 35:
            fel.append(f"{p.name}: {ord_} ord utöver variabler (minst 35)")
        for krav in KRAV_PER_KATEGORI.get(kat, []):
            if krav not in body:
                fel.append(f"{p.name}: saknar {krav!r}")
        if kat == "notis" and "sokande" in body:
            fel.append(f"{p.name}: notis får inte innehålla sökande")
    assert not fel, "\n".join(fel)


def test_mallar_laddas_och_fylls():
    from diarium.katalog import ladda_mallar
    m = ladda_mallar()
    assert len(m) == len(files("mallar"))
    t = m["besvarshanvisning"]["text"].replace("{{huvudman}}", "X AB")
    assert "X AB" in t and "tre veckor" in t


def test_inga_skuggade_testfunktioner():
    """En testfunktion med samma namn som en annan i samma fil ersätter den tyst."""
    import ast
    fel = []
    for p in (Path(__file__).parent).glob("test_*.py"):
        namn = [n.name for n in ast.parse(p.read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)]
        fel += [f"{p.name}: {n}" for n in set(namn) if namn.count(n) > 1]
    assert not fel, fel


def test_taggreferenser_finns():
    """Backtickade taggar under ## Taggar i uppdragen måste vara slugs i taggar.json."""
    from diarium.katalog import ladda_taggar
    slugs = {t["slug"] for t in ladda_taggar()}
    fel = []
    for p in files("uppdrag"):
        m = re.search(r"^## Taggar\n(.*?)(?=^## )", p.read_text(encoding="utf-8"), re.S | re.M)
        for s in re.findall(r"^- `([a-z0-9-]+)`", m.group(1) if m else "", re.M):
            if s not in slugs:
                fel.append(f"{p.name}: okänd tagg {s}")
    assert not fel, fel


def test_verktyg_i_uppdrag_finns():
    """Verktyg som nämns under ## Verktyg i ordning måste finnas i MCP-servern (mall- och uppdrags-id i citat undantas)."""
    src = (C.parent / "mcp_server.py").read_text(encoding="utf-8")
    verktyg = set(re.findall(r'name="([a-z_]+)"', src))
    fel = []
    for p in files("uppdrag"):
        m = re.search(r"^## Verktyg i ordning\n(.*?)(?=^## )", p.read_text(encoding="utf-8"), re.S | re.M)
        for rad in (m.group(1) if m else "").splitlines():
            n = re.match(r"\d+\. `([a-z_]+)", rad.strip())
            if n and n.group(1) not in verktyg:
                fel.append(f"{p.name}: okänt verktyg {n.group(1)}")
    assert not fel, fel
