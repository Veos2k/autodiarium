"""Styrelsens rum S10 (docs/plan/2026-12-14_styrelsens_rum.md): årsrapporten. En PDF för ett år med statistik,
tillsyn, styrdokumentens läge och antalet incidenter. Bara antal, inga namn (B5, beslut av användaren 2026-12-14)."""
from datetime import date

import pymupdf

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s2 import _soup
from test_styrelsens_rum_s8 import _incident


def _text(r):
    with pymupdf.open(stream=r.content, filetype="pdf") as d:
        return " ".join("".join(p.get_text() for p in d).split())


def test_arsrapporten_har_antal_och_inga_namn(env):
    client, db = env
    logga_in(client, "ADMIN")
    _incident(client)
    ar = date.today().year
    logga_in(client, "HUVUDMAN")
    form = _soup(client, "/huvudman/tillsyn").select_one("#arsrapport form[action='/huvudman/arsrapport.pdf']")
    assert form is not None and form.select_one(f"select[name=ar] option[value='{ar}']")
    r = client.get(f"/huvudman/arsrapport.pdf?ar={ar}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert f"arsrapport-{ar}.pdf" in r.headers["content-disposition"]
    text = _text(r)
    for del_ in (f"Årsrapport {ar}", "Personuppgiftsincidenter", "Incidenter som registrerades under året: 1", "Styrdokument", "Gäller:",
                 "Tillsyn", "Beslut fattade av AI-stödet: 0", "Rutin: begäran om allmän handling: Saknas"):
        assert del_ in text, del_
    # Inga namn: varken användarnas, personernas i registret eller rubriker.
    namn = [r[0] for r in __import__("sqlite3").connect(db).execute(
        "SELECT namn FROM anvandare UNION SELECT namn FROM person WHERE namn IS NOT NULL LIMIT 200")]
    assert namn and not [n for n in namn if n and n in text]
    assert "Kalle" not in text and "elevlista" not in text
    assert client.get("/huvudman/arsrapport.pdf?ar=1999").status_code == 400
    assert client.get(f"/huvudman/arsrapport.pdf?ar={ar + 1}").status_code == 400


def test_bara_styrelsen_och_registratorn_far_arsrapporten(env):
    client, db = env
    for roll in ("ADMIN", "SYSADMIN"):
        logga_in(client, roll)
        assert client.get("/huvudman/arsrapport.pdf").status_code == 200, roll
    for roll in ("REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get("/huvudman/arsrapport.pdf", follow_redirects=False).status_code in (403, 303), roll


def test_tillsynen_och_arsrapporten_raknar_lika(env):
    """Granskningen 2026-12-14: talen i tillsynen, incidenttabellen och årsrapporten ska stämma med varandra. Förut räknade
    tillsynen dokument som bara krävs vid behov (7 / 17) men inte årsrapporten (7 av 15), och incidentrutan räknade bara
    incidenter utan IMY-steg medan tabellen visade alla."""
    import re
    import sqlite3
    client, db = env
    logga_in(client, "ADMIN")
    aid = _incident(client)
    _incident(client, "Borttappad usb-sticka")
    uid = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid} AND mall = 'IMY_72H'")
    assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", data={"imy": "ANMALD"},
                       headers={"X-CSRF": client.cookies.get("csrf", "")}).status_code == 200

    logga_in(client, "HUVUDMAN")
    t = _soup(client, "/huvudman/tillsyn")
    tal = " ".join(t.select_one("#tillsyn .tillsyn-grid").get_text(" ").split())
    oppna_i_tabellen = sum(1 for tr in t.select("#incidenter tbody tr") if "Pågår" in tr.get_text())
    assert oppna_i_tabellen == 2
    assert f"Öppna personuppgiftsincidenter: {oppna_i_tabellen}, varav utan IMY-steget: 1" in tal
    # Styrdokumenten: samma räkning (styrdokument.rakna) i rutan och i årsrapporten, och rutan säger vad som inte räknas.
    m = re.search(r"(\d+) / (\d+) Gällande styrdokument Av dem som krävs nu", tal)
    assert m, tal
    from diarium import db as ddb, styrdokument
    conn = ddb.connect(db)
    r = styrdokument.rakna(conn)
    conn.close()
    assert (int(m[1]), int(m[2])) == (r["GALLER"], r["totalt"])
    assert f"Räknas inte: {r['vid_behov']} vid behov" in tal
    text = _text(client.get(f"/huvudman/arsrapport.pdf?ar={date.today().year}"))
    assert f"Gäller: {r['GALLER']} av {r['totalt']} som krävs nu" in text
    assert "Incidenter som registrerades under året: 2, varav öppna nu: 2" in text
    assert "Anmälda till IMY: 1" in text and "Utan IMY-steget nu: 1" in text
    # Styrelsens Idag räknar likadant.
    sek = _soup(client, "/huvudman").select_one("#styrdokument-styrelsen").get_text(" ")
    assert f"Gäller {r['GALLER']}" in " ".join(sek.split())
