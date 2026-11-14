"""Namn i det som går ut (T13–T21 i docs/plan/2026-11-13_utgaende_texter.md; användaren 2026-11-14: "Yes, do all 9
in the way you recommended", loggen enligt (a)). Varje test går över HTTP där en användare kan göra samma sak.
Filnamn, rubriker och avsändare sätts ibland med SQL: de är fält som en användare fyller i (uppladdning, ärendets
rubrik, handlingens avsändare), och testet gäller vad som händer med dem när de går ut."""
import io
import json
import sqlite3
import zipfile

from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401
from test_flode import _med_handlingar, _post, _soup

ELEV = "Kalle Elevsson"


def _c(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _elev(db):
    """En elev i registret (namnet är det som letas efter i texterna)."""
    c = _c(db)
    if not c.execute("SELECT 1 FROM person WHERE namn = ?", (ELEV,)).fetchone():
        c.execute("INSERT INTO person (typ, kalla, namn, fornamn, efternamn, klass) VALUES ('ELEV', 'MANUELL', ?, 'Kalle', "
                  "'Elevsson', '7B')", (ELEV,))
        c.commit()
    c.close()


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _besluta(client, bid):
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    r = htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1])
    client.cookies.clear()
    return r


def test_t13_t16_t17_paketet_och_beslutet_har_inga_namn(env):
    client, db = env
    _elev(db)
    bid = _med_handlingar(db)
    c = _c(db)
    # En anonym person med e-post, en begäran med elevens namn och klass, en fil som heter som eleven.
    c.execute("UPDATE begaran SET sokande = NULL, sokande_kontakt = 'kalle.pappa@example.se', onskad_form = 'EPOST', "
              "begaran_text = ? WHERE id = ?", (f"Allt om min son {ELEV} i 7B och kränkningen", bid))
    c.commit()
    # Filerna är append-only: namnen som de laddades upp med jämförs i stället för att ändras.
    orig = {x[0].rsplit(".", 1)[0] for x in c.execute(
        "SELECT ursprungsnamn FROM fil WHERE ursprungsnamn IS NOT NULL AND handling_id IN "
        "(SELECT handling_id FROM begaran_handling WHERE begaran_id = ?)", (bid,))}
    r = _besluta(client, bid)
    assert r.status_code == 200, r.text
    besl = c.execute("SELECT f.extraherad_text FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id "
                     "WHERE b.arende_id = (SELECT arende_id FROM begaran WHERE id = ?) ORDER BY b.id DESC",
                     (bid,)).fetchone()[0] or ""
    assert "Kalle" not in besl and "Elevsson" not in besl and "7B" not in besl, "inga namn eller klasser i beslutet (T16)"
    assert "Allt om min son [namn] i [klass] och kränkningen" in besl, "begärans egna ord står kvar"
    assert "kalle.pappa@example.se" not in besl and "anonym" in besl, "aldrig adressen som namn (T17)"

    logga_in(client, "ADMIN")
    text = _soup(client, f"/begaran/{bid}").select_one("section#nu textarea[name=text]").get_text()
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": text, "max_antal": "2"})
    assert r.status_code == 200, r.text
    token = r.json()["lank"].rsplit("/", 1)[1]
    hid = rader(db, f"SELECT svar_handling_id FROM begaran WHERE id = {bid}")
    assert rader(db, f"SELECT mottagare FROM handling WHERE id = {hid}") == "Den som begärde", "T17"
    client.cookies.clear()
    r = client.post(f"/hamta/{token}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    namn = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    filer = [n for n in namn if n != "beslut.pdf"]
    assert filer, namn
    import re
    assert all(re.fullmatch(r"\d{4}-\d{4}-\d{5}(-\d+)?(\.[a-z0-9]+)?", n) for n in filer), namn
    assert not any(o and o in n for o in orig for n in filer), (orig, namn)
    c.close()


def test_t14_diarieutdraget_doljer_avsandaren_i_elevarenden(env):
    client, db = env
    c = _c(db)
    # Provdatat har inget elevärende med handlingar: ett ärende blir ett kränkningsärende (elevhälsans väg skapar
    # samma sak: ett ärende av typen KRANKNING med anmälan och mejl i).
    h = c.execute("SELECT h.id, a.id AS aid, a.arende_nr FROM handling h JOIN arende a ON a.id = h.arende_id "
                  "WHERE a.typ = 'ARENDE' AND COALESCE(h.allman_status, '') != 'EJ_ALLMAN' ORDER BY h.id").fetchone()
    c.execute("UPDATE arende SET typ = 'KRANKNING' WHERE id = ?", (h["aid"],))
    c.execute("UPDATE handling SET avsandare = ?, sekretess_falt = '[]' WHERE id = ?", (f"{ELEV}s mamma", h["id"]))
    c.commit()
    logga_in(client, "ADMIN")
    r = client.get("/diarieutdrag.csv")
    rad = [x.split(";") for x in r.text.lstrip("\ufeff").splitlines()[1:] if x.split(";")[1] == h["arende_nr"]]
    assert rad and all(x[4] == "[sekretess]" and x[5] == "[sekretess]" for x in rad), rad
    assert "Elevsson" not in r.text
    # Negativt: andra ärenden visar avsändaren som förut.
    rader_ = [x.split(";") for x in r.text.lstrip("\ufeff").splitlines()[1:]]
    assert any(x[4] not in ("", "[sekretess]") for x in rader_)
    c.close()


def test_t15_oppna_diariet_visar_sorten_inte_klagomalets_rubrik(env):
    client, db = env
    from test_bladdra import _publik_handling
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/uppgifter", data={"portal": "pa"},
                       headers={"X-CSRF": client.cookies.get("csrf", "")}).status_code == 204
    client.cookies.clear()
    hid = _publik_handling(db)  # granskad, allmän och prövad: som i test_bladdra
    c = _c(db)
    aid = c.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    assert aid, "handlingen ligger i ett ärende"
    c.execute("UPDATE arende SET sekretess_lagrum = NULL WHERE id = ?", (aid,))
    # Ett klagomål registreras med rubriken som skolan skriver; en handling i det kan vara allmän och prövad.
    c.execute("UPDATE arende SET typ = 'KLAGOMAL', rubrik = ? WHERE id = ?", (f"Klagomål om hur {ELEV} i 7B behandlas", aid))
    c.commit()
    sida = client.get(f"/oppet/arenden/{aid}")
    assert sida.status_code == 200
    assert "Elevsson" not in sida.text and "Klagomål" in sida.text
    sok = client.get("/oppet", params={"q": "Elevsson"})
    assert f"/oppet/arenden/{aid}" not in sok.text and f"/oppet/handlingar/{hid}" not in sok.text, "ingen träff på rubriken"
    # Registratorn ser rubriken som den är (negativt test: bara det öppna diariet visar sorten).
    logga_in(client, "ADMIN")
    assert "Elevsson" in client.get(f"/arenden/{aid}").text
    c.close()


def test_t18_utdraget_till_kommunen_som_det_oppna_diariet(env):
    client, db = env
    from diarium import utdrag
    c = _c(db)
    h = c.execute("SELECT h.id, f.id AS fid FROM handling h JOIN arende a ON a.id = h.arende_id JOIN fil f ON f.handling_id = h.id "
                  "WHERE a.typ = 'BEGARAN_GDPR' AND h.allman_status = 'ALLMAN' ORDER BY h.id").fetchone()
    orig = c.execute("SELECT ursprungsnamn FROM fil WHERE id = ?", (h["fid"],)).fetchone()[0] or "finns-inte"
    k = c.execute("SELECT id FROM arende WHERE typ NOT IN ('KRANKNING', 'ELEVHALSA', 'FRANVARO') ORDER BY id").fetchone()[0]
    c.execute("UPDATE arende SET typ = 'KLAGOMAL', rubrik = ? WHERE id = ?", (f"Klagomål om {ELEV}", k))
    c.commit()
    arenden, handlingar = utdrag.urval(c, "2000-01-01", "2100-01-01", maskning=True)
    g = next(x for x in handlingar if x["id"] == h["id"])
    assert g["avsandare"] in ("[sekretess]", "", None) and g["mottagare"] in ("[sekretess]", "", None), g
    assert not any("Elevsson" in (a.get("rubrik") or "") for a in arenden)
    filer = utdrag._filer(c, None, [x for x in handlingar if x["id"] == h["id"]], True, False)
    assert filer and all(r["ursprungsnamn"] is None and orig.rsplit(".", 1)[0] not in r["fil"] for r, _ in filer)
    # Utan maskning följer allt med som i diariet (negativt test).
    _a, utan = utdrag.urval(c, "2000-01-01", "2100-01-01", maskning=False)
    assert any("Elevsson" in (a.get("rubrik") or "") for a in _a)
    c.close()


def test_t19_loggexporten_har_inga_namn_men_loggen_har_allt(env):
    client, db = env
    _elev(db)
    c = _c(db)
    hid = c.execute("SELECT id FROM handling WHERE granskad_av IS NOT NULL AND allman_status = 'ALLMAN' ORDER BY id").fetchone()[0]
    logga_in(client, "ADMIN")
    r = client.post(f"/api/handlingar/{hid}", data={"avsandare": f"{ELEV} <kalle@example.se>"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert c.execute("SELECT COUNT(*) FROM audit_logg WHERE efter LIKE '%Elevsson%'").fetchone()[0] >= 1, "loggen har allt"
    client.cookies.clear()
    logga_in(client, "REVISOR")
    ex = client.get("/api/logg/export")
    assert ex.status_code == 200
    assert "Elevsson" not in ex.text and "kalle@example.se" not in ex.text
    assert "ändrad" in ex.text
    assert "Rita Registrator" not in ex.text.split("\n", 1)[1], "personalens namn i fritext blir [namn]"
    # Kedjan i loggen är hel: exporten ändrar inget i diariet.
    assert "hel" in client.get("/logg/verifiera").text.lower()
    # Bara revisorn exporterar (negativt test).
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert client.get("/api/logg/export").status_code == 403
    c.close()


def test_t20_varning_och_spärr_for_elevens_namn(env):
    client, db = env
    _elev(db)
    from diarium.service import elevnamn_i_text
    c = _c(db)
    assert elevnamn_i_text(c, f"Mejl om {ELEV}") == [ELEV]
    assert elevnamn_i_text(c, "Elevsson har slutat") == [ELEV]
    assert elevnamn_i_text(c, "Kalle är ett vanligt förnamn") == [], "förnamnet ensamt räknas inte"
    assert elevnamn_i_text(c, "Elevsson", bara_hela=True) == []
    gid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND b.forlangd_at IS NULL ORDER BY b.id").fetchone()[0]
    logga_in(client, "ADMIN")
    assert not _soup(client, f"/begaran/{gid}").select_one("#namn-varning")
    r = client.post(f"/api/begaran/{gid}/gdpr-forlang", data={"skal": f"Många handlingar om {ELEV}"}, headers=_h(client))
    assert r.status_code == 204, r.text
    v = _soup(client, f"/begaran/{gid}").select_one("#namn-varning")
    assert v and "skälet för mer tid" in v.get_text() and "Elevsson" not in v.get_text()
    # Ett beslut med elevens hela namn i övervägandena sparas inte.
    bid = _med_handlingar(db)
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/beslut/{bid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/begaran/{bid}/beslut"})
    form = el if el.name == "form" else el.find_parent("form")
    form.find("textarea", attrs={"name": "motivering"}).string = f"Uppgifterna om {ELEV} är känsliga."
    r = htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "motivering", r.text
    assert "eleven" in r.text
    c.close()


def test_t21_kanalen_i_klagomal_ar_ett_val(env, klagomal_ai):
    from test_klagomal import _klagomal
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    r = client.post(f"/api/klagomal/{aid}/falt", data={"kanal": f"Mejl från {ELEV}"}, headers=_h(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "kanal", r.text
    assert client.post(f"/api/klagomal/{aid}/falt", data={"kanal": "Brev"}, headers=_h(client)).status_code == 200
