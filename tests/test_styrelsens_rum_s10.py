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
    for del_ in (f"Årsrapport {ar}", "Personuppgiftsincidenter", "Incidenter under året: 1", "Styrdokument", "Gäller:",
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
