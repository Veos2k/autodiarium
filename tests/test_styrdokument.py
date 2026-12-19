"""Styrdokument (användaren 2026-10-18, 2026-11-03, 2026-11-04): planer, rutiner, beslut, redigerare,
ta bort utkast, avgiftsbeslutets koppling till inställningarna och IHP.

Samlar tidigare test_styrdokument.py, test_styrdokument_foljs.py och test_styrdokument_redigerare.py."""
import json
import os
import re
import sqlite3

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

APP_JS = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js")


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _signerad_pdf(text):
    from test_styrdokument_signatur import signera_pdf_pades
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    return signera_pdf_pades(d.tobytes())


def _lage(client):
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    return {a.get_text(strip=True): tr["data-lage"] for tr in s.select("tr[data-lage]") for a in tr.select("td a")[:1]}


def _avgift_notis(client):
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    n = s.select_one("#avgifter #avgift-beslut")
    return n.get_text(" ", strip=True) if n else ""


def test_oversikt_utkast_ta_bort_underskrift_redigerare_och_roller(env):
    """Samlar översikt, avgiftsmall, markdown-redigerare, ta bort utkast, digital/skannad signering, ny version och T3."""
    from diarium import styrdokument
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Översikt + saknade dokument på Idag & Inställningar.
    lage = _lage(client)
    assert lage["Beslut om gallring"] == "SAKNAS" and lage["Policy för dataskydd och informationssäkerhet"] == "SAKNAS"
    assert lage["Systematisk arkivförteckning"] == "SAKNAS"
    assert "saknas" in BeautifulSoup(client.get("/").text, "html.parser").select_one("#styrdokument-att-gora").get_text()
    assert "saknas" in BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#styrdokument summary").get_text()

    # 2. Tidigare test_styrdokument_redigerare.py: avgiftsbelopp i mallen, markdown-redigerare, ta bort utkast.
    avg_text = BeautifulSoup(client.get("/installningar/styrdokument/beslut_avgifter").text, "html.parser").select_one("#sd-text").get_text()
    assert "{{avgift_text}}" not in avg_text and " kr" in avg_text
    r_avg = client.post("/api/styrdokument/beslut_avgifter/utkast", data={"text": avg_text}, headers=_h(client))
    assert r_avg.status_code == 200
    sid_avg = r_avg.json()["id"]
    s_avg = BeautifulSoup(client.get("/installningar/styrdokument/beslut_avgifter").text, "html.parser")
    knappar = s_avg.select_one("#underskrift .knapprad.underskrift-knappar").find_all("button")
    assert [b.get_text(strip=True) for b in knappar] == ["Registrera det underskrivna dokumentet", "Ta bort utkastet"]
    bort = s_avg.find("form", id=knappar[1]["form"])
    assert bort and bort["hx-post"] == f"/api/styrdokument/{sid_avg}/ta-bort" and bort.get("hx-confirm") and not bort.find("input")
    assert client.post(bort["hx-post"], headers=_h(client)).status_code in (200, 204)
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid_avg}") == "BORTTAGET"

    # Redigeraren står på redigeringssidan sedan styrelsens rum S2 (B2, beslut av användaren 2026-12-14: texten ändras
    # bara av den som har checkat ut dokumentet). Förut stod den på dokumentets sida; testet följer med dit.
    assert client.post("/api/styrdokument/plan_krankande/checka-ut", headers=_h(client)).status_code == 200
    ta_plan = BeautifulSoup(client.get("/installningar/styrdokument/plan_krankande/redigera").text,
                            "html.parser").select_one("form[hx-post='/api/styrdokument/plan_krankande/checka-in'] textarea")
    assert ta_plan.has_attr("data-mkd") and ta_plan["name"] == "text"
    assert client.post("/api/styrdokument/plan_krankande/slapp", headers=_h(client)).status_code == 200
    js = open(APP_JS, encoding="utf-8").read()
    assert 'querySelectorAll("textarea[data-mkd]")' in js and "contentEditable" in js
    for knapp in ("Rubrik", "Mellanrubrik", "Underrubrik", "Fet", "Kursiv", "Genomstruken", "Kod i texten", "Länk", "Punktlista",
                  "Numrerad lista", "Citat", "Kodblock", "Avdelare", "Tabell", "Ny rad under", "Ta bort kolumnen", "Ångra", "Markdown"):
        assert re.search(r'"%s"' % knapp, js), knapp
    assert "<blockquote>" in js and "<pre><code>" in js and "~~" in js and "data-just" in js

    # 3. Beslut om gallring: saknade variabler 400, utkast, PDF med kontrollkod, digital signering, ny version ersätter.
    s = BeautifulSoup(client.get("/installningar/styrdokument/beslut_gallring").text, "html.parser")
    text = s.select_one("#sd-text").get_text()
    assert "{{gallringsbeslut_kommun}}" in text and "gallringsbeslut_kommun" in s.select_one("#text .notis").get_text()
    assert "## Underskrift" not in text
    r_bad = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text}, headers=_h(client))
    assert r_bad.status_code == 400 and "gallringsbeslut kommun" in r_bad.text
    text = text.replace("{{gallringsbeslut_kommun}}", "Exempel kommuns gallringsbeslut KS 2024/12")
    text = text.replace("{{kommun}}", "Exempelkommun").replace("{{huvudman}}", "Skolan AB")
    sid = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text}, headers=_h(client)).json()["id"]
    assert _lage(client)["Beslut om gallring"] == "UNDERSKRIFT"
    assert BeautifulSoup(client.get("/installningar/styrdokument/beslut_gallring").text, "html.parser").select_one(
        f"#underskrift a[href='/api/styrdokument/{sid}/pdf']")
    pdf = client.get(f"/api/styrdokument/{sid}/pdf").content
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    kod = styrdokument.kontrollkod(dict(c.execute("SELECT * FROM styrdokument WHERE id = ?", (sid,)).fetchone()))
    c.close()
    assert kod in " ".join("".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf")).split())
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("a.pdf", pdf, "application/pdf")},
                       data={"bekraftar": "1"}, headers=h).status_code == 400
    r_jpg = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("a.jpg", b"\xff\xd8x", "image/jpeg")}, headers=h)
    assert r_jpg.status_code == 400 and "Bekräfta" in r_jpg.text
    r_fkod = client.post(f"/api/styrdokument/{sid}/underskriven",
                         files={"file": ("a.pdf", _signerad_pdf("Kontrollkod: S999-ABCDEF"), "application/pdf")}, headers=h)
    assert r_fkod.status_code == 400 and "kontrollkoden" in r_fkod.text
    r_ok = client.post(f"/api/styrdokument/{sid}/underskriven",
                       files={"file": ("a.pdf", _signerad_pdf(f"Kontrollkod: {kod}"), "application/pdf")}, headers=h)
    assert r_ok.status_code == 200, r_ok.text
    hid = r_ok.json()["handling_id"]
    assert rader(db, f"SELECT signering FROM styrdokument WHERE id = {sid}") == "DIGITAL"
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}").startswith("Beslut om gallring")
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    assert _lage(client)["Beslut om gallring"] == "GALLER"

    sid2 = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text + "\nNy rad."}, headers=_h(client)).json()["id"]
    client.get(f"/api/styrdokument/{sid2}/pdf")
    assert client.post(f"/api/styrdokument/{sid2}/underskriven", files={"file": ("b.jpg", b"\xff\xd8y", "image/jpeg")},
                       data={"bekraftar": "1"}, headers=h).status_code == 200
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "ERSATT"
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid2}") == "GALLER"

    # 4. T3: bara registratorn (BESLUTSFATTARE och REVISOR nekas).
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/installningar/styrdokument").status_code == 403
    assert client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": "x"}, headers=_h(client)).status_code == 403
    logga_in(client, "REVISOR")
    assert client.post(f"/api/styrdokument/{sid_avg}/ta-bort", headers=_h(client)).status_code in (403, 404)


def test_andrade_avgifter_kraver_nytt_beslut(env):
    """Tidigare test_styrdokument_foljs.py: ändrade avgiftsbelopp i inställningarna varnar om nytt beslut."""
    from test_styrdokument_publicering import _registrera
    client, db = env
    logga_in(client, "ADMIN")
    assert "inte fastställt" in _avgift_notis(client)
    fore = sqlite3.connect(db).execute("SELECT varde FROM installning WHERE nyckel = 'avgift_kopia_kr_per_sida'").fetchone()[0]
    _registrera(client, "beslut_avgifter")
    assert _avgift_notis(client).startswith("Beloppen är de som står i")
    assert client.post("/api/installningar/uppgifter", data={"avgift_kopia_kr_per_sida": str(int(fore) + 1)},
                       headers=_h(client)).status_code < 400
    text = _avgift_notis(client)
    assert "inte de som står i" in text and "nytt beslut" in text
    client.post("/api/installningar/uppgifter", data={"avgift_kopia_kr_per_sida": fore}, headers=_h(client))
    assert _avgift_notis(client).startswith("Beloppen är de som står i")


def test_ihp_rader_sju_ar_och_utkast_rensas(env):
    """IHP-layout (tidigare test_ihp_lade.py), synkade huvudmansuppgifter, 7-årsregel och utkastrensning."""
    client, db = env
    logga_in(client, "ADMIN")
    # Synkar nya huvudmansuppgifter från Inställningar innan första IHP-utkastet skapas.
    assert client.post("/api/installningar/uppgifter", data={"huvudman_enheter": "Solbackens förskola och F–9"},
                       headers=_h(client)).status_code == 200
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
    # Tidigare test_ihp_lade.py: läsbar översiktstabell, hopfällda redigeringspaneler/rutiner, synkad huvudman, #nasta-bar.
    assert not s.select("table.ihp-typer")
    processer = s.select("details.ihp-process")
    assert len(processer) >= 5
    for p in processer:
        assert p.select_one("table.ihp-oversikt") is not None
        red = p.select_one("details.ihp-redigera-typer")
        assert red is not None and not red.has_attr("open") and red.select("fieldset.ihp-typ-kort")
        assert red.select_one("details.ihp-2029") is not None
    rut = s.select_one("details#ihp-rutiner")
    assert rut is not None and not rut.has_attr("open") and rut.select("textarea[name^='r_']")
    hm = s.select_one("#ihp-huvudman").get_text(" ", strip=True)
    assert "Exempelskolan AB" in hm and "556000-0000" in hm and "Solbackens förskola och F–9" in hm
    assert "Solbackens förskola och F–9" in s.select_one("#u-skolenheter").get_text()
    assert s.select_one("#ihp-kommun-2029") is not None and not s.select_one("#ihp-kommun-2029").has_attr("open")
    assert s.select_one("#ai-andra") is None
    bar = s.select_one("#nasta-bar")
    assert bar is not None and not bar.has_attr("hidden")

    namn = [i["value"] for i in s.select("input[name^='t_3.3_'][name$='_namn']") if i.get("value")]
    assert "Åtgärdsprogram" in namn and len(namn) >= 5
    form = {i["name"]: i.get("value", "") for i in s.select("#ihp-form input[name]")}
    for sel in s.select("#ihp-form select[name]"):
        o = sel.select_one("option[selected]") or sel.select_one("option")
        form[sel["name"]] = o["value"]
    for t in s.select("#ihp-form textarea[name]"):
        form[t["name"]] = t.get_text()
    n = int(form["t_3.4_n"])
    form[f"t_3.4_{n - 1}_namn"] = "Semesterlistor"
    form[f"t_3.4_{n - 1}_bevarande"] = "2"
    r_bad = client.post("/api/ihp/utkast", data=form, headers=_h(client))
    assert r_bad.status_code == 400 and "sju år" in r_bad.text
    form[f"t_3.4_{n - 1}_stod"] = "Exempel kommuns gallringsbeslut"
    assert client.post("/api/ihp/utkast", data=form, headers=_h(client)).status_code == 200
    plan = json.loads(rader(db, "SELECT plan_json FROM ihp_version WHERE status = 'UTKAST'"))
    p34 = [p for p in plan["processer"] if p["kod"] == "3.4"][0]
    assert {"namn": "Semesterlistor", "bevarande": 2}.items() <= [t for t in p34["typer"] if t["namn"] == "Semesterlistor"][0].items()
    r_p35 = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "3"}, headers=_h(client))
    assert r_p35.status_code == 400 and "sju år" in r_p35.text
    assert "Åtgärdsprogram" in client.get("/ihp").text

    # Ändrad plan tar bort utkastet för underskrift.
    client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "12"}, headers=_h(client))
    assert client.post("/api/ihp/underskrift", headers=_h(client)).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM styrdokument WHERE nyckel = 'ihp' AND status = 'UTKAST'") == 1
    assert _lage(client)["Informationshanteringsplan"] == "UNDERSKRIFT"
    client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "11"}, headers=_h(client))
    assert rader(db, "SELECT COUNT(*) FROM styrdokument WHERE nyckel = 'ihp' AND status = 'UTKAST'") == 0
