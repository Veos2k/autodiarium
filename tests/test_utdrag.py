"""Utdrag för en period, med eller utan maskning, och inläsning av en hel export på sidan Säkerhetskopia
(användaren 2026-11-02: "export and import that is system-wide ... in a commonly used format that Exempelkommun can
import ... choose a time period and export with or without maskings"). Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
import zipfile
from urllib.parse import urlencode

import pymupdf
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in, rader  # noqa: E402,F401


def _post(client, data):
    return client.post("/api/sakerhetskopia/jobb", content=urlencode(data, doseq=True), follow_redirects=False,
                       headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf"),
                                "Content-Type": "application/x-www-form-urlencoded"})


def _redo(client, tmp_path):
    logga_in(client, "SYSADMIN")
    r = client.post("/api/sakerhetskopia/installning", data={"backup_mapp": str(tmp_path / "kopior")},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200, r.text


def _utdrag(client, db, **data):
    r = _post(client, {"typ": "UTDRAG", **data})
    assert r.status_code in (200, 204), r.text
    j = rader(db, "SELECT status || '|' || COALESCE(fel, '') || '|' || COALESCE(json_extract(resultat, '$.namn'), '') "
                  "FROM jobb WHERE typ = 'UTDRAG' ORDER BY id DESC LIMIT 1").split("|")
    assert j[0] == "KLAR", j
    r = client.get(f"/sakerhetskopia/ladda-ner?namn={j[2]}")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    return j[2], r.content


def _csv(z, namn):
    pre = z.namelist()[0].split("/")[0]
    return list(csv.DictReader(io.StringIO(z.read(f"{pre}/{namn}").decode("utf-8-sig")), delimiter=";"))


def _hemlig(db):
    """En handling med en dold avsändare i seeden, och dess datum."""
    c = sqlite3.connect(db)
    # Ändrat medvetet (analysen 2026-11-02, 1.3): seeden har nu en godkänd maskning i den första sådana handlingen.
    # Här behövs en handling utan godkänd maskning; den maskade prövas i test_utdrag_med_godkand_maskning.
    r = c.execute("SELECT id, avsandare, substr(COALESCE(inkom_at, upprattad_at), 1, 10) FROM handling "
                  "WHERE sekretess_falt LIKE '%avsandare%' AND avsandare != '' AND id NOT IN (SELECT f.handling_id "
                  "FROM maskning m JOIN fil f ON f.id = m.fil_id WHERE m.status = 'GODKAND') ORDER BY id LIMIT 1").fetchone()
    c.close()
    assert r, "seeden har en handling med dold avsändare"
    return r


def test_utdrag_med_och_utan_maskning(env, tmp_path):
    client, db = env
    _redo(client, tmp_path)
    hid, avsandare, dag = _hemlig(db)
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    form = s.select_one("form#utdrag")
    assert form.select_one("input[name=fran][type=date]") and form.select_one("input[name=till][type=date]")
    assert {i["value"] for i in form.select("input[name=maskning]")} == {"1", "0"}
    assert form.select_one("input[name=maskning][checked]")["value"] == "1", "med maskning är förvalt"
    assert {i["value"] for i in form.select("input[name=format]")} == {"paket", "xlsx"}

    namn, data = _utdrag(client, db, fran="2000-01-01", till="2100-12-31", format="paket", maskning="1")
    assert namn.endswith("-maskat.zip")
    z = zipfile.ZipFile(io.BytesIO(data))
    pre = z.namelist()[0].split("/")[0]
    assert {f"{pre}/{n}" for n in ("README.txt", "diarieforteckning.xlsx", "arenden.csv", "handlingar.csv", "filer.csv",
                                   "diarium.json", "MANIFEST.sha256")} <= set(z.namelist())
    for rad in z.read(f"{pre}/MANIFEST.sha256").decode().splitlines():
        sha, fil = rad.split("  ", 1)
        assert hashlib.sha256(z.read(f"{pre}/{fil}")).hexdigest() == sha, fil
    handl = _csv(z, "handlingar.csv")
    hemlig = next(h for h in handl if h["Diarienummer"].endswith(rader(db, f"SELECT substr(lopnr, 6) FROM handling WHERE id = {hid}")))
    assert hemlig["Avsändare"] == "[sekretess]" and avsandare not in z.read(f"{pre}/handlingar.csv").decode("utf-8-sig")
    assert avsandare not in z.read(f"{pre}/diarium.json").decode()
    filer = _csv(z, "filer.csv")
    undantagen = [f for f in filer if f["Diarienummer"] == hemlig["Diarienummer"]]
    assert undantagen and all(f["Läge"] == "Följer inte med (sekretess)" and not f["Ursprungligt namn"] for f in undantagen)
    pdf = pymupdf.open(stream=z.read(f"{pre}/{undantagen[0]['Fil i paketet']}"), filetype="pdf")
    assert "omfattas av sekretess" in pdf[0].get_text()
    ej = rader(db, "SELECT COUNT(*) FROM handling WHERE allman_status = 'EJ_ALLMAN'")
    assert len(handl) == rader(db, "SELECT COUNT(*) FROM handling") - ej, "inte allmänna handlingar följer inte med"
    assert not any(a["Sort"].startswith("BEGARAN") for a in _csv(z, "arenden.csv")), "sorten i klartext"
    js = json.loads(z.read(f"{pre}/diarium.json"))
    assert js["maskning"] is True and js["antal"]["handlingar"] == len(handl)

    # Utan maskning: allt som i diariet, också originalfilen. Kräver anledning (analysen 2026-11-02, 1.4).
    namn, data = _utdrag(client, db, fran="2000-01-01", till="2100-12-31", format="paket", maskning="0",
                         anledning="Överlämning till arkivmyndighet")
    z = zipfile.ZipFile(io.BytesIO(data))
    hemlig = next(h for h in _csv(z, "handlingar.csv") if h["Diarienummer"] == hemlig["Diarienummer"])
    assert hemlig["Avsändare"] == avsandare and namn.endswith("-omaskat.zip")
    assert len(_csv(z, "handlingar.csv")) == rader(db, "SELECT COUNT(*) FROM handling")
    sha = rader(db, f"SELECT sha256 FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'")
    assert any(f["SHA-256"] == sha and f["Läge"] == "Som i diariet" for f in _csv(z, "filer.csv"))

    # Bara en period, och bara Excel.
    namn, data = _utdrag(client, db, fran=dag, till=dag, format="xlsx", maskning="1")
    assert namn.endswith(".xlsx") and data[:2] == b"PK"
    blad = zipfile.ZipFile(io.BytesIO(data)).read("xl/workbook.xml").decode()
    assert all(f'name="{n}"' in blad for n in ("Om utdraget", "Ärenden", "Handlingar", "Filer"))
    strangar = zipfile.ZipFile(io.BytesIO(data)).read("xl/sharedStrings.xml").decode()
    assert dag in strangar and "2000-01-01" not in strangar

    # Utdraget står i listan, och loggen säger vem och vad men inget innehåll.
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    rad = next(tr for tr in s.select("#exporter tbody tr") if "utan maskning" in tr.get_text())
    assert "Utdrag" in rad.get_text()
    logg = rader(db, "SELECT efter FROM audit_logg WHERE kanal = 'utdrag' ORDER BY id DESC LIMIT 1")
    assert '"maskning": true' in logg and avsandare not in logg


def test_utdrag_maskar_med_godkand_maskning(env, tmp_path):
    """En fil med en godkänd maskning följer med maskad (rutan svärtad, texten borta), inte som en ersättning."""
    client, db = env
    _redo(client, tmp_path)
    hid, _, dag = _hemlig(db)
    from diarium.service import pdf_fran_markdown
    from diarium.store import Store
    pdf = pdf_fran_markdown("# Anmälan\n\nHEMLIGTNAMN skrev till skolan.")
    store = Store(os.environ["DIARIUM_STORE"])
    sha = store.write(pdf)
    ruta = pymupdf.open(stream=pdf, filetype="pdf")[0].search_for("HEMLIGTNAMN")[0]
    c = sqlite3.connect(db)
    with c:
        fid = c.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
                        "VALUES (?, ?, 'application/pdf', ?, 'HEMLIGTNAMN.pdf', 'BILAGA', '2026-01-01')", (hid, sha, len(pdf))).lastrowid
        c.execute("INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status) "
                  "VALUES (?, 0, ?, ?, ?, ?, 'OSL 23 kap. 2 §', 'ANVANDARE', 'GODKAND')",
                  (fid, ruta.x0 - 1, ruta.y0 - 1, ruta.x1 + 1, ruta.y1 + 1))
    c.close()
    _, data = _utdrag(client, db, fran=dag, till=dag, format="paket", maskning="1")
    z = zipfile.ZipFile(io.BytesIO(data))
    maskad = next(f for f in _csv(z, "filer.csv") if f["Läge"] == "Maskad")
    assert "HEMLIGTNAMN" not in maskad["Fil i paketet"] and not maskad["Ursprungligt namn"]
    pre = z.namelist()[0].split("/")[0]
    text = "".join(p.get_text() for p in pymupdf.open(stream=z.read(f"{pre}/{maskad['Fil i paketet']}"), filetype="pdf"))
    assert "HEMLIGTNAMN" not in text


def test_utdrag_fel_och_roller(env, tmp_path):
    client, db = env
    _redo(client, tmp_path)
    assert _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "", "format": "paket", "maskning": "1"}).status_code == 400
    assert _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "2026-13-01", "format": "paket", "maskning": "1"}).status_code == 400
    assert _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "2026-12-31", "format": "doc", "maskning": "1"}).status_code == 400
    r = _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "2026-12-31", "format": "paket"})
    assert r.status_code == 400 and "maskning" in r.text, "med eller utan maskning måste väljas"
    for roll in ("ADMIN", "BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        r = _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "2026-12-31", "format": "paket", "maskning": "0"})
        assert r.status_code == 403, roll
    assert rader(db, "SELECT COUNT(*) FROM jobb WHERE typ = 'UTDRAG'") == 0


def test_arkivpaket_for_en_period(env, tmp_path):
    client, db = env
    _redo(client, tmp_path)
    _, _, dag = _hemlig(db)
    r = _post(client, {"typ": "EARKIV", "fran": dag, "till": dag, "pdfa": "0"})
    assert r.status_code in (200, 204), r.text
    status, fel = rader(db, "SELECT status || '|' || COALESCE(fel, '') FROM jobb WHERE typ = 'EARKIV'").split("|")
    assert status == "KLAR", fel
    efter = json.loads(rader(db, "SELECT efter FROM audit_logg WHERE kanal = 'earkiv' ORDER BY id DESC LIMIT 1"))
    assert efter["period"] == [dag, dag]
    assert efter["handlingar"] == rader(db, "SELECT COUNT(*) FROM handling WHERE allman_status != 'EJ_ALLMAN' "
                                            f"AND substr(COALESCE(inkom_at, upprattad_at), 1, 10) = '{dag}'")


def test_las_in_en_hel_export(env, tmp_path):
    """Import i hela systemet: en hel export läses in som en återställning, med en kopia först."""
    client, db = env
    _redo(client, tmp_path)
    assert _post(client, {"typ": "EXPORT", "krypterad": "0"}).status_code in (200, 204)
    exp = rader(db, "SELECT json_extract(resultat, '$.namn') FROM jobb WHERE typ = 'EXPORT'")
    fore = rader(db, "SELECT COUNT(*) FROM handling")
    c = sqlite3.connect(db)
    with c:  # något händer efter exporten
        c.execute("UPDATE handling SET beskrivning = 'Ändrad efter exporten' WHERE id = (SELECT MIN(id) FROM handling)")
    c.close()
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    form = s.select_one(f'#exporter form:has(input[name=export][value="{exp}"])')
    assert form and form.select_one("input[name=typ]")["value"] == "ATERSTALL"
    r = _post(client, {"typ": "ATERSTALL", "export": exp, "bekraftelse": "ja"})
    assert r.status_code == 400
    r = _post(client, {"typ": "ATERSTALL", "export": exp, "bekraftelse": "ÅTERSTÄLL"})
    assert r.status_code in (200, 204), r.text
    status, fel = rader(db, "SELECT status || '|' || COALESCE(fel, '') FROM jobb WHERE typ = 'ATERSTALL'").split("|")
    assert status == "KLAR", fel
    assert rader(db, "SELECT COUNT(*) FROM handling") == fore
    assert rader(db, "SELECT COUNT(*) FROM handling WHERE beskrivning = 'Ändrad efter exporten'") == 0
    assert json.loads(rader(db, "SELECT resultat FROM jobb WHERE typ = 'ATERSTALL'"))["sakerhetskopia_fore"].startswith("diarium-")
    assert client.get("/sakerhetskopia").status_code == 200, "inloggningen finns kvar"
    # Ett utdrag går inte att läsa in (det är inte hela diariet).
    namn, _ = _utdrag(client, db, fran="2000-01-01", till="2100-12-31", format="xlsx", maskning="1")
    _post(client, {"typ": "ATERSTALL", "export": namn, "bekraftelse": "ÅTERSTÄLL"})
    assert "hel export" in rader(db, "SELECT fel FROM jobb WHERE typ = 'ATERSTALL' ORDER BY id DESC LIMIT 1")


def test_utdrag_med_godkand_maskning(env, tmp_path):
    """Demon har en godkänd maskning (telefonnumret i anmälan om kränkande behandling): i det maskade utdraget följer
    filen med, maskad (analysen 2026-11-02, 1.3)."""
    client, db = env
    _redo(client, tmp_path)
    hid = rader(db, "SELECT f.handling_id FROM maskning m JOIN fil f ON f.id = m.fil_id WHERE m.status = 'GODKAND' LIMIT 1")
    assert hid, "seeden har en godkänd maskning"
    nr = rader(db, f"SELECT substr(lopnr, 6) FROM handling WHERE id = {hid}")
    namn, data = _utdrag(client, db, fran="2000-01-01", till="2100-12-31", format="paket", maskning="1")
    z = zipfile.ZipFile(io.BytesIO(data))
    pre = z.namelist()[0].split("/")[0]
    filer = [f for f in _csv(z, "filer.csv") if f["Diarienummer"].endswith(nr)]
    maskad = [f for f in filer if f["Fil i paketet"].endswith("-maskad.pdf")]
    assert maskad, filer
    pdf = pymupdf.open(stream=z.read(f"{pre}/{maskad[0]['Fil i paketet']}"), filetype="pdf")
    text = "".join(p.get_text() for p in pdf)
    # Den maskade sidan sparas som bild (ingen text kvar under rutan); den är inte platshållaren.
    assert "070-214 55 18" not in text and "omfattas av sekretess" not in text, "maskad, inte undantagen"
    assert len(pdf) >= 1 and pdf[0].get_images(), "sidan finns med"
    logga_in(client, "ADMIN")
    assert _post(client, {"typ": "UTDRAG", "fran": "2000-01-01", "till": "2100-12-31"}).status_code in (303, 403)


def _ladda_upp(client, namn, data):
    return client.post("/api/sakerhetskopia/ladda-upp-export", files={"fil": (namn, data, "application/octet-stream")},
                       headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}, follow_redirects=False)


def test_ladda_upp_en_export(env, tmp_path):
    """En export går att ladda upp på sidan (analysen 2026-11-02, 2.2), till exempel vid en flytt till en ny server.
    Den kontrolleras och hamnar i listan, där den läses in som förut."""
    import tarfile
    client, db = env
    _redo(client, tmp_path)
    assert _post(client, {"typ": "EXPORT", "krypterad": "0"}).status_code in (200, 204)
    exp = rader(db, "SELECT json_extract(resultat, '$.namn') FROM jobb WHERE typ = 'EXPORT'")
    r = client.get(f"/sakerhetskopia/ladda-ner?namn={exp}")
    assert r.status_code == 200
    targz = r.content
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    form = s.select_one("#exporter form[hx-post='/api/sakerhetskopia/ladda-upp-export']")
    assert form and form["hx-encoding"] == "multipart/form-data" and form.select_one("input[type=file][name=fil][required]")
    r = client.post("/api/sakerhetskopia/ta-bort", data={"namn": exp}, headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 204 and exp not in client.get("/sakerhetskopia").text

    # Fel fil, och en export som inte stämmer med sina kontrollsummor: 400, inget sparas.
    assert _ladda_upp(client, "anteckning.txt", b"hej").status_code == 400
    assert _ladda_upp(client, "export-x.tar.gz", b"inte en tar").status_code == 400
    with tarfile.open(fileobj=io.BytesIO(targz)) as t:
        medlemmar = {m.name: (m, t.extractfile(m).read() if m.isfile() else None) for m in t.getmembers()}
    andrad = io.BytesIO()
    with tarfile.open(fileobj=andrad, mode="w:gz") as t:
        for namn, (m, innehall) in medlemmar.items():
            if innehall is not None and namn.endswith(".csv"):
                innehall = innehall + b"\nfusk"
                m.size = len(innehall)
            t.addfile(m, io.BytesIO(innehall) if innehall is not None else None)
    r = _ladda_upp(client, f"{exp}.tar.gz", andrad.getvalue())
    assert r.status_code == 400 and "kontrollsummor" in r.json()["detail"]
    assert exp not in client.get("/sakerhetskopia").text

    # Rätt export, som zip: den hamnar i listan med Läs in.
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        for namn, (m, innehall) in medlemmar.items():
            if innehall is not None:
                z.writestr(namn, innehall)
    r = _ladda_upp(client, "flytt.zip", zbuf.getvalue())
    assert r.status_code == 204, r.text
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    assert s.select_one(f'#exporter form:has(input[name=export][value="{exp}"]) input[name=typ][value=ATERSTALL]')
    assert _ladda_upp(client, f"{exp}.tar.gz", targz).status_code == 400, "samma namn två gånger"
    logg = json.loads(rader(db, "SELECT efter FROM audit_logg WHERE kanal = 'export' ORDER BY id DESC LIMIT 1"))
    assert logg == {"namn": exp, "uppladdad": True}
    r = _post(client, {"typ": "ATERSTALL", "export": exp, "bekraftelse": "ÅTERSTÄLL"})
    assert r.status_code in (200, 204), r.text
    assert rader(db, "SELECT status FROM jobb WHERE typ = 'ATERSTALL' ORDER BY id DESC LIMIT 1") == "KLAR"
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        assert _ladda_upp(client, f"{exp}.tar.gz", targz).status_code == 403, roll


def test_utdrag_utan_maskning_kraver_anledning_och_syns_for_revisor(env, tmp_path):
    """Analysen 2026-11-02 (1.4): utdrag utan maskning kräver en anledning, som loggas och syns för revisorn."""
    client, db = env
    _redo(client, tmp_path)
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    assert s.select_one("form#utdrag input[name=anledning]") is not None

    # Utan maskning utan anledning -> 400 med X-Fel-Falt: anledning.
    r = _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "2026-12-31", "format": "paket", "maskning": "0"})
    assert r.status_code == 400 and r.headers.get("x-fel-falt") == "anledning"
    r_tom = _post(client, {"typ": "UTDRAG", "fran": "2026-01-01", "till": "2026-12-31", "format": "paket",
                           "maskning": "0", "anledning": "   "})
    assert r_tom.status_code == 400 and r_tom.headers.get("x-fel-falt") == "anledning"

    # Med maskning krävs ingen anledning.
    namn_m, _ = _utdrag(client, db, fran="2026-01-01", till="2026-12-31", format="xlsx", maskning="1")
    assert namn_m.endswith("-maskat.xlsx")

    # Utan maskning med anledning -> lyckas, loggas och syns i revisorns loggexport.
    anledning = "Systembyte efter styrelsebeslut"
    namn_u, _ = _utdrag(client, db, fran="2026-01-01", till="2026-12-31", format="xlsx", maskning="0",
                        anledning=anledning)
    assert namn_u.endswith("-omaskat.xlsx")
    efter = json.loads(rader(db, "SELECT efter FROM audit_logg WHERE kanal = 'utdrag' ORDER BY id DESC LIMIT 1"))
    assert efter["maskning"] is False and efter["anledning"] == anledning

    logga_in(client, "REVISOR")
    exp_csv = client.get("/api/logg/export")
    assert exp_csv.status_code == 200 and anledning in exp_csv.text


def test_utdrag_strommar_filer_till_zip(env, tmp_path, monkeypatch):
    """Analysen 2026-11-02 (2.3): filerna skrivs en i taget till zip-filen i stället för att läsas i minnet samtidigt."""
    client, db = env
    _redo(client, tmp_path)
    from diarium import utdrag
    # Kontrollera att originalfiler strömmas via strömhjälparen (inte utdrag._las i _filer för hela paketet).
    strommade = []
    orig = utdrag._stromma_fil
    def spara_anrop(z, arkivnamn, store, sha):
        strommade.append(arkivnamn)
        return orig(z, arkivnamn, store, sha)
    monkeypatch.setattr(utdrag, "_stromma_fil", spara_anrop)
    namn, data = _utdrag(client, db, fran="2000-01-01", till="2100-12-31", format="paket", maskning="0",
                         anledning="Kontroll av strömmat paket")
    assert len(strommade) >= 5, "originalfilerna strömmades direkt till zip-filen"
    z = zipfile.ZipFile(io.BytesIO(data))
    pre = z.namelist()[0].split("/")[0]
    manifest = z.read(f"{pre}/MANIFEST.sha256").decode().splitlines()
    assert len(manifest) >= len(strommade) + 6
    for rad in manifest:
        sha, fil = rad.split("  ", 1)
        assert hashlib.sha256(z.read(f"{pre}/{fil}")).hexdigest() == sha, fil

