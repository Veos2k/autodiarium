"""Ladda ner på båda statistiksidorna (användaren 2026-11-02: "They always only show the first chart. It should show
all the charts and numbers that are available on the current statistics view"). Filen har varje del som sidan visar:
rubrik, diagram och siffror, i alla format. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import io
import json
import os
import sys
import zipfile

import pymupdf
from bs4 import BeautifulSoup
from pptx import Presentation

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401

FORMAT = ("xlsx", "csv", "pdf", "pptx", "json", "svg", "png")


def _rubriker(client, sida):
    s = BeautifulSoup(client.get(sida).text, "html.parser")
    return [next(h.stripped_strings) for h in s.select("main section.stat-sektion > h2")], s  # utan ?-hjälpen


def _filer(client, vag):
    ut = {}
    for f in FORMAT:
        r = client.get(f"{vag}{'&' if '?' in vag else '?'}format={f}")
        assert r.status_code == 200, (f, r.text[:300])
        assert "attachment" in r.headers["content-disposition"]
        ut[f] = r.content
    return ut


def _text(filer):
    """Texten i varje format."""
    pdf = "".join(p.get_text() for p in pymupdf.open(stream=filer["pdf"], filetype="pdf"))
    prs = Presentation(io.BytesIO(filer["pptx"]))
    pptx = "\n".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
    pptx += "\n".join(c.text for sl in prs.slides for sh in sl.shapes if sh.has_table for r in sh.table.rows for c in r.cells)
    z = zipfile.ZipFile(io.BytesIO(filer["xlsx"]))
    xlsx = z.read("xl/sharedStrings.xml").decode() if "xl/sharedStrings.xml" in z.namelist() else ""
    return {"csv": filer["csv"].decode("utf-8-sig"), "pdf": " ".join(pdf.split()), "pptx": pptx, "xlsx": xlsx,
            "json": filer["json"].decode(), "svg": filer["svg"].decode()}


def _alla_delar(rubriker, filer, diagram):
    text = _text(filer)
    for f in ("csv", "pdf", "pptx", "xlsx", "json"):
        for h in rubriker:
            assert h in text[f] or h.replace("Visa per ", "") in text[f], (f, h)
    data = json.loads(filer["json"])
    assert [d["rubrik"] for d in data["delar"] if d["rubrik"] in rubriker] == [h for h in rubriker if h in [d["rubrik"] for d in data["delar"]]]
    assert all(d["tabeller"] or d["fakta"] for d in data["delar"]), "varje del har sina siffror"
    z = zipfile.ZipFile(io.BytesIO(filer["xlsx"]))
    assert len([n for n in z.namelist() if n.startswith("xl/media/")]) == diagram, "ett diagram per del med diagram"
    assert len([n for n in z.namelist() if n.startswith("xl/worksheets/sheet")]) == len(data["delar"]) + 1
    assert filer["svg"].decode().count('<g transform="translate(0 ') == diagram, "alla diagram i bilden, under varandra"
    assert filer["png"][:8] == b"\x89PNG\r\n\x1a\n" and filer["pdf"][:4] == b"%PDF"
    assert len(Presentation(io.BytesIO(filer["pptx"])).slides) >= len(data["delar"]) + 2


def test_diariets_statistik_laddas_ner_hel(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    rubriker, s = _rubriker(client, "/statistik?skala=kvartal")
    assert len(rubriker) == 8 and rubriker[1] == "Per process"
    lankar = [a["href"] for a in s.select(".stat-ladda a")]
    # Ändrat medvetet (Decision #5 / P4-SLIM-07): sidorna visar 4 nedladdningsknappar (Excel, CSV, PDF, PowerPoint);
    # JSON/SVG/PNG-knapparna är dolda men alla format fungerar fortsatt i /statistik/export.
    assert len(lankar) == 4 and all("skala=kvartal" in h and "fran=" in h for h in lankar)
    filer = _filer(client, "/statistik/export?skala=kvartal")
    _alla_delar([h.replace("Handlingar per kvartal", "Handlingar per kvartal") for h in rubriker], filer, diagram=7)
    assert "Klara inom tidsmålet" in _text(filer)["csv"], "fakta under rubrikerna kommer med"
    logga_in(client, "ADMIN")
    assert client.get("/statistik/export?format=pdf").status_code == 200
    logga_in(client, "EHT")
    assert client.get("/statistik/export?format=pdf", follow_redirects=False).status_code in (303, 403)


def test_elevhalsans_statistik_laddas_ner_hel(env):
    client, db = env
    logga_in(client, "EHT")
    skapa_elevarende(client, "KRANKNING")
    rubriker, s = _rubriker(client, "/eht/statistik?skala=vecka")
    rubriker = [h for h in rubriker if h != "Läget"]  # Läget är nyckeltalen överst i filen
    lankar = [a["href"] for a in s.select(".stat-ladda a")]
    # Ändrat medvetet (Decision #5 / P4-SLIM-07): 4 nedladdningsknappar (Excel, CSV, PDF, PowerPoint) i UI.
    assert len(lankar) == 4 and all(h.startswith("/eht/statistik/export?format=") and "skala=vecka" in h for h in lankar)
    filer = _filer(client, "/eht/statistik/export?skala=vecka")
    _alla_delar(rubriker, filer, diagram=2)
    text = _text(filer)["csv"]
    assert "Öppna elevärenden" in text and "Dokumentera vad som hände" in text
    namn = rader(db, "SELECT namn FROM person WHERE typ = 'ELEV' LIMIT 1")
    assert namn not in text, "bara antal, inga namn"
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        r = client.get("/eht/statistik/export?format=csv", follow_redirects=False)
        assert r.status_code in (303, 403), (roll, r.status_code)


def test_statistik_sidor_och_rapport_har_samma_nyckeltal(env):
    """Sidan och exportrapporten (statistik_rapport) använder samma underlag och visar exakt samma nyckeltal."""
    client, _db = env
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/statistik?skala=manad").text, "html.parser")
    sida_kpi = [(k.select_one(".kpi-etikett").get_text(strip=True), k.select_one(".kpi-tal").get_text(strip=True))
                for k in s.select(".stat-kpi .kpi-kort")]
    rapport = json.loads(client.get("/statistik/export?format=json&skala=manad").text)
    rapp_kpi = [(e, str(t)) for e, t, _ in rapport["nyckeltal"]]
    assert sida_kpi and sida_kpi == rapp_kpi

    logga_in(client, "EHT")
    s2 = BeautifulSoup(client.get("/eht/statistik?skala=manad").text, "html.parser")
    sida_eht = [(k.select_one(".kpi-etikett").get_text(strip=True), k.select_one(".kpi-tal").get_text(strip=True))
                for k in s2.select(".kpi-rad .kpi-kort")]
    rapp_eht = json.loads(client.get("/eht/statistik/export?format=json&skala=manad").text)
    assert sida_eht and sida_eht == [(e, str(t)) for e, t, _ in rapp_eht["nyckeltal"]]


def test_diariets_statistik_jamfor_med_aret_innan(env):
    """Analysen 2026-11-02 (6.2): diariets statistik jämför med samma period ett år tidigare, både på sidan och i exporten."""
    client, db = env
    import sqlite3
    # Lägg in två kända handlingar: en i 2025-05 och en i 2026-05 så att jämförelsen har mätbara siffror.
    c = sqlite3.connect(db)
    with c:
        c.execute(
            "INSERT INTO handling (lopnr, riktning, allman_status, kanal, inkom_at, beskrivning, granskad_av, granskad_at) "
            "VALUES ('2025-99001', 'INKOMMEN', 'ALLMAN', 'EPOST', '2025-05-10T10:00:00Z', 'Fjolårets handling', 1, '2025-05-10T11:00:00Z')"
        )
        c.execute(
            "INSERT INTO handling (lopnr, riktning, allman_status, kanal, inkom_at, beskrivning, granskad_av, granskad_at) "
            "VALUES ('2026-99002', 'INKOMMEN', 'ALLMAN', 'EPOST', '2026-05-10T10:00:00Z', 'Årets handling', 1, '2026-05-10T11:00:00Z')"
        )
    c.close()

    logga_in(client, "BESLUTSFATTARE")
    url = "/statistik?skala=manad&fran=2026-05-01&till=2026-05-31"
    r = client.get(url)
    assert r.status_code == 200
    assert "ett år tidigare" in r.text and "2025-05-01" in r.text and "2025-05-31" in r.text

    s = BeautifulSoup(r.text, "html.parser")
    nya_kort = next(k for k in s.select(".stat-kpi .kpi-kort") if k.select_one(".kpi-etikett").get_text(strip=True) == "Nya handlingar")
    assert "ett år tidigare:" in nya_kort.select_one(".kpi-text").get_text()

    rapport = json.loads(client.get("/statistik/export?format=json&skala=manad&fran=2026-05-01&till=2026-05-31").text)
    nya_r = next(t for e, _, t in rapport["nyckeltal"] if e == "Nya handlingar")
    assert "ett år tidigare:" in nya_r
    assert rapport["matt"]["fjol"]["fran"] == "2025-05-01" and rapport["matt"]["fjol"]["till"] == "2025-05-31"
    assert rapport["matt"]["fjol"]["nya_handlingar"] >= 1


