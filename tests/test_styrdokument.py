"""Styrdokument (användaren 2026-10-18): planer, rutiner och beslut som styrelsen fastställer.

Samma flöde som delegationsbeslutet: utkast ur mallen, PDF med kontrollkod, underskrift på papper eller digitalt,
registrering i diariet. Först då gäller dokumentet. Översikten visar tydligt vad som gäller, vad som väntar på
underskrift och vad som saknas. Informationshanteringsplanen har en rad per typ av handling, och en tid under sju år
kräver stöd i kommunens gallringsbeslut (29 kap. 16 f § skollagen)."""
import json

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _signerad_pdf(text):
    """En PDF med texten och en kryptografiskt giltig PAdES-signatur (/Sig med /ByteRange och DER PKCS#7 /Contents).
    Uppdaterad 2026-11-30 (skärpt kontroll): tidigare användes en falsk PDF-kommentar som nu korrekt avvisas."""
    from test_styrdokument_signatur import signera_pdf_pades
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    return signera_pdf_pades(d.tobytes())


def _lage(client):
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    return {a.get_text(strip=True): tr["data-lage"] for tr in s.select("tr[data-lage]") for a in tr.select("td a")[:1]}


def test_oversikt_utkast_underskrift_och_ny_version(env):
    client, db = env
    logga_in(client, "ADMIN")
    lage = _lage(client)
    assert lage["Beslut om gallring"] == "SAKNAS" and lage["Policy för dataskydd och informationssäkerhet"] == "SAKNAS"
    assert lage["Systematisk arkivförteckning"] == "SAKNAS"
    # Idag och Inställningar visar vad som saknas.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert "saknas" in s.select_one("#styrdokument-att-gora").get_text()
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "saknas" in s.select_one("#styrdokument summary").get_text()
    # Mallen: det som saknas måste fyllas i först.
    s = BeautifulSoup(client.get("/installningar/styrdokument/beslut_gallring").text, "html.parser")
    text = s.select_one("#sd-text").get_text()
    assert "{{gallringsbeslut_kommun}}" in text and "gallringsbeslut_kommun" in s.select_one("#text .notis").get_text()
    assert "## Underskrift" not in text
    r = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 400 and "gallringsbeslut kommun" in r.text
    text = text.replace("{{gallringsbeslut_kommun}}", "Ekerö kommuns gallringsbeslut KS 2024/12")
    text = text.replace("{{kommun}}", "Ekerö").replace("{{huvudman}}", "Skolan AB")
    r = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert _lage(client)["Beslut om gallring"] == "UNDERSKRIFT"
    s = BeautifulSoup(client.get("/installningar/styrdokument/beslut_gallring").text, "html.parser")
    assert s.select_one(f"#underskrift a[href='/api/styrdokument/{sid}/pdf']")
    pdf = client.get(f"/api/styrdokument/{sid}/pdf").content
    from diarium import styrdokument
    import sqlite3
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    kod = styrdokument.kontrollkod(dict(c.execute("SELECT * FROM styrdokument WHERE id = ?", (sid,)).fetchone()))
    c.close()
    assert kod in " ".join("".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf")).split())
    h = {"X-CSRF": client.cookies.get("csrf")}
    # Utan underskrift: osignerat utkast, eller en skanning utan bekräftelse, registreras inte.
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("a.pdf", pdf, "application/pdf")},
                    data={"bekraftar": "1"}, headers=h)
    assert r.status_code == 400
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("a.jpg", b"\xff\xd8x", "image/jpeg")}, headers=h)
    assert r.status_code == 400 and "Bekräfta" in r.text
    # En digitalt signerad PDF med fel kontrollkod registreras inte. Med rätt kod behövs ingen bekräftelse.
    r = client.post(f"/api/styrdokument/{sid}/underskriven",
                    files={"file": ("a.pdf", _signerad_pdf("Kontrollkod: S999-ABCDEF"), "application/pdf")}, headers=h)
    assert r.status_code == 400 and "kontrollkoden" in r.text
    r = client.post(f"/api/styrdokument/{sid}/underskriven",
                    files={"file": ("a.pdf", _signerad_pdf(f"Kontrollkod: {kod}"), "application/pdf")}, headers=h)
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert rader(db, f"SELECT signering FROM styrdokument WHERE id = {sid}") == "DIGITAL"
    assert rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}").startswith("Beslut om gallring")
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "UPPRATTAD"
    assert _lage(client)["Beslut om gallring"] == "GALLER"
    # En ny version ersätter den gamla när den registreras.
    sid2 = client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": text + "\nNy rad."}, headers=_h(client)).json()["id"]
    client.get(f"/api/styrdokument/{sid2}/pdf")
    r = client.post(f"/api/styrdokument/{sid2}/underskriven", files={"file": ("b.jpg", b"\xff\xd8y", "image/jpeg")},
                    data={"bekraftar": "1"}, headers=h)
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "ERSATT"
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid2}") == "GALLER"


def test_avgiftsbeslutet_far_beloppen_fran_installningarna(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/styrdokument/beslut_avgifter").text, "html.parser")
    text = s.select_one("#sd-text").get_text()
    assert "{{avgift_text}}" not in text and " kr" in text


def test_bara_registratorn(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/installningar/styrdokument").status_code == 403
    assert client.post("/api/styrdokument/beslut_gallring/utkast", data={"text": "x"}, headers=_h(client)).status_code == 403


def test_ihp_rader_per_typ_och_sju_ar(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/ihp").text, "html.parser")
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
    r = client.post("/api/ihp/utkast", data=form, headers=_h(client))
    assert r.status_code == 400 and "sju år" in r.text
    form[f"t_3.4_{n - 1}_stod"] = "Ekerö kommuns gallringsbeslut"
    r = client.post("/api/ihp/utkast", data=form, headers=_h(client))
    assert r.status_code == 200, r.text
    plan = json.loads(rader(db, "SELECT plan_json FROM ihp_version WHERE status = 'UTKAST'"))
    p34 = [p for p in plan["processer"] if p["kod"] == "3.4"][0]
    assert {"namn": "Semesterlistor", "bevarande": 2} .items() <= [t for t in p34["typer"] if t["namn"] == "Semesterlistor"][0].items()
    # Processens tid: under sju år kräver kommunens gallringsbeslut.
    r = client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "3"}, headers=_h(client))
    assert r.status_code == 400 and "sju år" in r.text
    # Läsvyn visar raderna (här mallen, eftersom ingen plan gäller än).
    assert "Åtgärdsprogram" in client.get("/ihp").text


def test_andrad_plan_tar_bort_utkastet_for_underskrift(env):
    client, db = env
    logga_in(client, "ADMIN")
    client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "12"}, headers=_h(client))
    assert client.post("/api/ihp/underskrift", headers=_h(client)).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM styrdokument WHERE nyckel = 'ihp' AND status = 'UTKAST'") == 1
    assert _lage(client)["Informationshanteringsplan"] == "UNDERSKRIFT"
    client.post("/api/ihp/utkast", data={"p_3.5_bevarandetid": "11"}, headers=_h(client))
    assert rader(db, "SELECT COUNT(*) FROM styrdokument WHERE nyckel = 'ihp' AND status = 'UTKAST'") == 0
