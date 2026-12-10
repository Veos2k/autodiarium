"""Styrdokumenten utåt (användaren 2026-11-03): "Alla styrdokument ska vara allmänna", utom personuppgiftsbiträdesavtal
som skolan inte väljer att publicera. En kopia i en mapp på filservern som väljs vid installationen, utan standard. Ett
dokument som redan är underskrivet kan laddas upp direkt. Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import os
import sqlite3

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrdokument import _h

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _registrera(client, nyckel, fil=("a.jpg", b"\xff\xd8avgift", "image/jpeg")):
    text = BeautifulSoup(client.get(f"/installningar/styrdokument/{nyckel}").text, "html.parser").select_one("#sd-text").get_text()
    import re
    text = re.sub(r"\{\{\s*\w+\s*\}\}", "ifyllt", text)
    r = client.post(f"/api/styrdokument/{nyckel}/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    sid = r.json()["id"]
    client.get(f"/api/styrdokument/{sid}/pdf")
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": fil}, data={"bekraftar": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text[:300]
    return r.json()["handling_id"]


def _oppen(db):
    from diarium.api import app
    return TestClient(app)  # utan inloggning


def test_den_oppna_sidan_visar_det_som_galler(env):
    client, db = env
    logga_in(client, "ADMIN")
    _registrera(client, "beslut_avgifter")
    anonym = _oppen(db)
    s = BeautifulSoup(anonym.get("/styrdokument").text, "html.parser")
    rad = s.select_one("#gallande tr[data-nyckel=beslut_avgifter]")
    assert rad and rad.find("a", href="/styrdokument/beslut_avgifter/fil")
    # Utkast och det som saknas syns inte.
    assert not s.select_one("#gallande tr[data-nyckel=beslut_gallring]")
    r = anonym.get("/styrdokument/beslut_avgifter/fil")
    assert r.status_code == 200 and r.content == b"\xff\xd8avgift" and r.headers["content-type"].startswith("image/jpeg")
    assert "sandbox" in r.headers["content-security-policy"]
    s = BeautifulSoup(anonym.get("/styrdokument/beslut_avgifter").text, "html.parser")
    assert "Fastställt" in s.select_one("#dokumentet-lage").get_text() and s.select_one(".plan-text h2")
    assert anonym.get("/styrdokument/beslut_gallring").status_code == 404
    assert anonym.get("/styrdokument/finns_inte/fil").status_code == 404
    # Inställningar och dokumentets sida pekar till den öppna sidan.
    s = BeautifulSoup(client.get("/installningar/styrdokument/beslut_avgifter").text, "html.parser")
    assert s.select_one("#lage a[href='/styrdokument/beslut_avgifter']")
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    assert s.select_one("#publicering a[href='/styrdokument']")


def test_personuppgiftsbitradesavtalet_visas_bara_om_skolan_valjer_det(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _registrera(client, "personuppgiftsbitradesavtal")
    anonym = _oppen(db)
    s = BeautifulSoup(anonym.get("/styrdokument").text, "html.parser")
    rad = s.select_one("#gallande tr[data-nyckel=personuppgiftsbitradesavtal]")
    assert rad and not rad.find("a", href="/styrdokument/personuppgiftsbitradesavtal/fil") and "Begär" in rad.get_text()  # versalt sedan 2026-12-10 (länken till hjälpen)
    assert anonym.get("/styrdokument/personuppgiftsbitradesavtal/fil").status_code == 404
    # Inloggad i diariet: vägen till handlingen.
    s = BeautifulSoup(client.get("/styrdokument").text, "html.parser")
    assert s.select_one(f"tr[data-nyckel=personuppgiftsbitradesavtal] a[href='/handlingar/{hid}']")
    s = BeautifulSoup(client.get("/installningar/styrdokument/personuppgiftsbitradesavtal").text, "html.parser")
    assert s.select_one("form.sd-publicera input[value=av][checked]")
    # Fel roll (T3): revisorn får inte ändra.
    logga_in(client, "REVISOR")
    assert client.post("/api/styrdokument/personuppgiftsbitradesavtal/publicera", data={"publicera": "pa"},
                       headers=_h(client)).status_code == 403
    logga_in(client, "ADMIN")
    assert client.post("/api/styrdokument/beslut_avgifter/publicera", data={"publicera": "av"}, headers=_h(client)).status_code == 404
    assert client.post("/api/styrdokument/personuppgiftsbitradesavtal/publicera", data={"publicera": "pa"},
                       headers=_h(client)).status_code == 200
    assert anonym.get("/styrdokument/personuppgiftsbitradesavtal/fil").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE rad_id = 'publicera_personuppgiftsbitradesavtal'") == 1


def test_kopior_i_mappen_pa_filservern(env, tmp_path_factory):
    client, db = env
    mapp = tmp_path_factory.mktemp("filserver") / "Styrdokument"  # inte i diariets egen mapp
    mapp.mkdir()
    logga_in(client, "ADMIN")
    _registrera(client, "beslut_avgifter")
    # Ingen mapp från början; bara systemadminen väljer den.
    s = BeautifulSoup(client.get("/installningar/styrdokument").text, "html.parser")
    assert "Inga kopior sparas" in s.select_one("#publicering").get_text()
    assert client.post("/api/installningar/styrdokument-mapp", data={"sokvag": str(mapp)}, headers=_h(client)).status_code == 403
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one("#styrdokument input#sd-mapp")["value"] == ""
    assert client.post("/api/installningar/styrdokument-mapp", data={"sokvag": "/etc"}, headers=_h(client)).status_code == 400
    assert client.post("/api/installningar/styrdokument-mapp", data={"sokvag": str(mapp / "saknas")},
                       headers=_h(client)).status_code == 400
    r = client.post("/api/installningar/styrdokument-mapp", data={"sokvag": str(mapp)}, headers=_h(client))
    assert r.status_code == 200 and f"{len(os.listdir(mapp))} nya filer" in r.text, r.text
    avg = [f for f in os.listdir(mapp) if f.startswith("Beslut om avgifter för kopior (gäller från ")]
    assert len(avg) == 1 and avg[0].endswith(".jpg")
    assert not [f for f in os.listdir(mapp) if ":" in f], "inga kolon i filnamnen (Windows)"
    andra = sorted(f for f in os.listdir(mapp) if f not in avg)
    # En ny version: den gamla flyttas till Tidigare.
    gammal = avg[0]
    os.rename(mapp / gammal, mapp / gammal.replace("(gäller från 20", "(gäller från 19"))
    logga_in(client, "ADMIN")
    _registrera(client, "beslut_avgifter", ("b.pdf", b"%PDF-1.4 skannad", "application/pdf"))
    assert sorted(os.listdir(mapp)) == sorted(andra + ["Beslut om avgifter för kopior (gäller från %s).pdf"
                                                        % gammal.split("från ")[1][:10], "Tidigare"])
    assert len(os.listdir(mapp / "Tidigare")) == 1
    # Ett personuppgiftsbiträdesavtal som inte publiceras får ingen kopia.
    _registrera(client, "personuppgiftsbitradesavtal")
    assert not [f for f in os.listdir(mapp) if f.startswith("Personuppgiftsbiträdesavtal")]
    # En inlämningsmapp går inte: diariet skulle läsa in kopiorna igen.
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar', ?)", (f'[{{"sokvag": "{mapp}"}}]',))
    c.commit()
    c.close()
    logga_in(client, "SYSADMIN")
    r = client.post("/api/installningar/styrdokument-mapp", data={"sokvag": str(mapp)}, headers=_h(client))
    assert r.status_code == 400 and "inlämningsmapp" in r.text


def test_ladda_upp_ett_fardigt_underskrivet_dokument(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar/styrdokument/policy_dataskydd").text, "html.parser")
    form = s.select_one("#fardigt form")
    assert form["hx-post"] == "/api/styrdokument/policy_dataskydd/fardigt" and ".docx" in form.find("input", type="file")["accept"]
    url = "/api/styrdokument/policy_dataskydd/fardigt"
    fil = {"file": ("Policy.docx", b"PK\x03\x04policy", DOCX)}
    assert client.post(url, files=fil, headers=_h(client)).status_code == 400, "en bekräftelse behövs"
    assert client.post(url, files={"file": ("a.exe", b"MZ", "application/x-msdownload")}, data={"bekraftar": "1"},
                       headers=_h(client)).status_code == 400
    assert client.post("/api/styrdokument/ihp/fardigt", files=fil, data={"bekraftar": "1"}, headers=_h(client)).status_code == 404
    logga_in(client, "REVISOR")
    assert client.post(url, files=fil, data={"bekraftar": "1"}, headers=_h(client)).status_code == 403
    logga_in(client, "ADMIN")
    r = client.post(url, files=fil, data={"bekraftar": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT COUNT(*) FROM styrdokument WHERE nyckel = 'policy_dataskydd' AND status = 'GALLER' AND text_md = ''") == 1
    assert rader(db, "SELECT COUNT(*) FROM styrdokument WHERE nyckel = 'policy_dataskydd' AND status = 'UTKAST'") == 0
    s = BeautifulSoup(_oppen(db).get("/styrdokument").text, "html.parser")
    rad = s.select_one("tr[data-nyckel=policy_dataskydd]")
    assert rad.find("a", href="/styrdokument/policy_dataskydd/fil")
    r = _oppen(db).get("/styrdokument/policy_dataskydd/fil")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and ".docx" in r.headers["content-disposition"]
