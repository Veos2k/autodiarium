"""Styrelsens rum S7 (docs/plan/2026-12-14_styrelsens_rum.md): "Att besluta" på styrelsens Idag, och mejlpåminnelser
(B5, beslut av användaren 2026-12-14)."""
import sqlite3
from datetime import datetime, timedelta

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot
from test_styrelsens_rum_s2 import SIDA, _soup, klocka  # noqa: F401
from test_styrelsens_rum_s5 import kommentera
from test_styrelsens_rum_s6 import _ny_version, klar_for_beslut, skriv_under


def _att_besluta(client):
    # Ändrat medvetet (D9, docs/plan/2026-12-22_granskning_design.md): det som ska göras nu står i den enda listan
    # Att göra; det som saknas eller ska ses över står i delen Styrdokument.
    sida = _soup(client, "/huvudman")
    return [li.get_text(" ", strip=True) for li in sida.select("#huvudman-att-gora li, #att-besluta-lista li")], sida


def test_att_besluta_visar_underskrift_oversyn_saknas_och_nya_kommentarer(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    rader_, sek = _att_besluta(client)
    # Seedad demo: dokument som saknas för 2027 står där, inte de som bara krävs vid behov.
    assert "Saknas för 2027 Rutin: begäran om allmän handling" in rader_
    assert not any("Beslut om gallring" in r for r in rader_)
    # Topprutan räknar och länkar.
    antal = sum(r.startswith("Saknas") for r in rader_)
    rad = sek.select_one("#huvudman-att-gora a[href='#styrdokument-styrelsen']")
    assert rad and f"{antal} saknas" in rad.get_text() and sek.select_one("details#styrdokument-styrelsen #att-besluta-lista")

    _ny_version(client)
    sid = klar_for_beslut(client)
    rader_, sek = _att_besluta(client)
    rad = next(r for r in rader_ if "Rutin: begäran om allmän handling" in r and "Skriv under" in r)
    assert sek.find("a", href=SIDA + "#beslut")
    # Inte två gånger på sidan.
    assert sum("Rutin: begäran om allmän handling" in r for r in rader_) == 1
    assert "Rutin: begäran om allmän handling" in sek.select_one("#att-gora").get_text(" ")
    assert skriv_under(client, sid).status_code == 200
    rader_, _ = _att_besluta(client)
    assert any("Väntar på fler underskrifter" in r and "1 av 2" in r for r in rader_)
    assert not any("Skriv under" in r and "Rutin: begäran" in r for r in rader_)
    logga_in_ledamot(client)
    rader_, _ = _att_besluta(client)
    assert any("Skriv under" in r and "Rutin: begäran om allmän handling" in r for r in rader_)

    # Nya kommentarer: ledamoten kommenterar, ordföranden ser det tills hen har öppnat dokumentet.
    assert kommentera(client, "En fråga.").status_code == 200
    rader_, _ = _att_besluta(client)
    assert not any("ny kommentar" in r.lower() for r in rader_)  # sin egen
    logga_in(client, "HUVUDMAN")
    rader_, _ = _att_besluta(client)
    assert any("1 ny kommentar" in r and "Rutin: begäran om allmän handling" in r for r in rader_)
    client.get(SIDA)
    rader_, _ = _att_besluta(client)
    assert not any("ny kommentar" in r.lower() for r in rader_)


def test_delegationen_som_ska_ses_over_star_i_att_besluta(env, klocka):
    """Delegationsbeslutet har inget slutdatum; det gäller tills styrelsen beslutar nytt. Det ses över varje år, som
    styrdokumenten (förslag, inte beslutat: F13)."""
    client, db = env
    assert rader(db, "SELECT COUNT(*) FROM delegation WHERE status = 'GALLER'") == 1
    logga_in(client, "HUVUDMAN")
    rader_, _ = _att_besluta(client)
    assert not any("Delegationsbeslutet" in r for r in rader_)
    klocka[0] = klocka[0] + timedelta(days=400)
    rader_, sek = _att_besluta(client)
    assert any("Delegationsbeslutet" in r and "se över" in r.lower() for r in rader_)
    assert "registratorn" in next(r for r in rader_ if "Delegationsbeslutet" in r)


def test_styrelsen_far_mejl_om_det_som_vantar_pa_underskrift(env, monkeypatch):
    from diarium import db as ddb, epostnotis
    client, db = env
    c = sqlite3.connect(db)
    c.execute("UPDATE anvandare SET epost = 'ordforande@exempel.se' WHERE namn = 'Hugo Huvudman'")
    c.execute("UPDATE anvandare SET epost = 'ledamot@exempel.se', epost_valt = 1, epost_ny = 1, epost_sorter = '[\"styrdok_kommentar\"]' "
              "WHERE namn = 'Lena Ledamot'")
    c.commit()
    c.close()
    skickat = []
    skicka = lambda till, amne, text: skickat.append((till, amne, text))  # noqa: E731
    conn = ddb.connect(db)
    from diarium.service import stockholm_now
    assert set(epostnotis.sorter_for_roll("HUVUDMAN")) == {"styrdok_underskrift", "styrdok_oversyn", "styrdok_kommentar"}
    assert "styrdok_underskrift" not in epostnotis.sorter_for_roll("ADMIN")
    epostnotis.nya(conn, stockholm_now(), skicka)  # utgångspunkt: det som redan väntar mejlas inte
    assert skickat == []
    logga_in(client, "ADMIN")
    _ny_version(client)
    klar_for_beslut(client)
    epostnotis.nya(conn, stockholm_now(), skicka)
    assert [s[0] for s in skickat] == ["ordforande@exempel.se"]  # ledamoten valde bara kommentarer
    assert "Styrdokument" in skickat[0][2] and "Rutin" not in skickat[0][2]  # bara antal och steg, inga rubriker
    assert "/huvudman" in skickat[0][2] or "Logga in" in skickat[0][2]
    conn.close()
