"""Arbetsdagar, skolans tidsmål i arbetsdagar, påminnelsen till anonym sökande och beslutets Skolans överväganden."""
import json
import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup

from diarium import service as svc
from diarium.db import connect
from test_beslut_dokument import BF, beslutstext, fatta, filer, inga_rester
from test_ui_flows import env, logga_in, rader, beslut_url  # noqa: F401
from test_autospara import _post

STHLM = ZoneInfo("Europe/Stockholm")


def tid(s):
    return datetime.fromisoformat(s).replace(tzinfo=STHLM)


# --- Helgdagar och arbetsdagar -------------------------------------------------------------------------------------

@pytest.mark.parametrize("ar, pask", [(2026, "2026-04-05"), (2027, "2027-03-28"), (2028, "2028-04-16"),
                                      (2029, "2029-04-01"), (2030, "2030-04-21"), (2031, "2031-04-13")])
def test_paskdagen(ar, pask):
    assert svc.pask_dag(ar) == date.fromisoformat(pask)


def test_helgdagar_2027():
    h = svc.svenska_helgdagar(2027)
    for datum, namn in (("2027-01-01", "Nyårsdagen"), ("2027-01-06", "Trettondedag jul"), ("2027-03-26", "Långfredagen"),
                        ("2027-03-28", "Påskdagen"), ("2027-03-29", "Annandag påsk"), ("2027-05-01", "Första maj"),
                        ("2027-05-06", "Kristi himmelsfärdsdag"), ("2027-06-06", "Sveriges nationaldag"),
                        ("2027-06-25", "Midsommarafton"), ("2027-06-26", "Midsommardagen"),
                        ("2027-11-06", "Alla helgons dag"), ("2027-12-24", "Julafton"), ("2027-12-25", "Juldagen"),
                        ("2027-12-26", "Annandag jul"), ("2027-12-31", "Nyårsafton")):
        assert h.get(date.fromisoformat(datum)) == namn, (datum, namn)


@pytest.mark.parametrize("ar, afton, helgon, kristi", [
    (2028, "2028-06-23", "2028-11-04", "2028-05-25"), (2029, "2029-06-22", "2029-11-03", "2029-05-10"),
    (2030, "2030-06-21", "2030-11-02", "2030-05-30"), (2031, "2031-06-20", "2031-11-01", "2031-05-22")])
def test_rorliga_helgdagar_2028_2031(ar, afton, helgon, kristi):
    h = svc.svenska_helgdagar(ar)
    namn = {v: k for k, v in h.items()}
    assert namn["Midsommarafton"] == date.fromisoformat(afton)
    assert namn["Midsommarafton"].weekday() == 4
    assert namn["Midsommardagen"] == date.fromisoformat(afton).replace(day=date.fromisoformat(afton).day + 1)
    assert namn["Alla helgons dag"] == date.fromisoformat(helgon) and namn["Alla helgons dag"].weekday() == 5
    assert namn["Kristi himmelsfärdsdag"] == date.fromisoformat(kristi) and namn["Kristi himmelsfärdsdag"].weekday() == 3


def test_ar_arbetsdag():
    assert svc.ar_arbetsdag(date(2027, 6, 24))  # torsdag
    assert not svc.ar_arbetsdag(date(2027, 6, 25))  # midsommarafton (fredag)
    assert not svc.ar_arbetsdag(date(2027, 6, 26)) and not svc.ar_arbetsdag(date(2027, 6, 27))  # helg
    assert not svc.ar_arbetsdag(date(2027, 3, 26)) and not svc.ar_arbetsdag(date(2027, 3, 29))  # långfredag, annandag påsk
    assert svc.ar_arbetsdag(datetime(2027, 6, 24, 15, 0))  # tar också datetime
    assert not svc.ar_arbetsdag(date(2027, 12, 31))  # nyårsafton
    assert svc.ar_arbetsdag(date(2028, 1, 3))


def test_arbetsdagar_fram():
    f = svc.arbetsdagar_fram
    assert f(date(2027, 6, 23), 0) == date(2027, 6, 23)  # onsdag, samma dag
    assert f(date(2027, 6, 26), 0) == date(2027, 6, 28)  # lördag räknas som mottagen måndag
    assert f(date(2027, 6, 24), 1) == date(2027, 6, 28)  # över midsommarafton och helg
    assert f(date(2027, 6, 24), 2) == date(2027, 6, 29)
    assert f(date(2028, 6, 22), 2) == date(2028, 6, 27)
    assert f(date(2027, 3, 25), 1) == date(2027, 3, 30)  # över långfredag och annandag påsk
    assert f(datetime(2027, 6, 4, 15, 0), 2) == date(2027, 6, 8)  # fredag: nationaldagen 6 juni är en söndag
    assert f(date(2027, 12, 23), 1) == date(2027, 12, 27)  # julafton är fredag


# --- Tidsmål i arbetsdagar -----------------------------------------------------------------------------------------

@pytest.fixture
def c(tmp_path):
    conn = connect(str(tmp_path / "d.db"))
    conn.row_factory = sqlite3.Row
    # Testerna nedan prövar bytet mellan ett kort och ett långt mål: samma arbetsdag och 2 arbetsdagar.
    # Standard är 2 arbetsdagar för båda (användaren 2026-10-08), se test_standard_ar_tva_arbetsdagar.
    conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_utan_sekretess_dagar', '0')")
    return conn


def handling(c, sekretess=None):
    return c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, sekretess_lagrum) "
                     "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-02-01T10:00:00', 'Protokoll', ?)",
                     (json.dumps(sekretess) if sekretess else None,)).lastrowid


def tidsmal(c, bid):
    return c.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid,)).fetchone()[0]


def test_standard_ar_tva_arbetsdagar(c):
    c.execute("DELETE FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'")
    assert svc.mal_dagar(c) == {"utan": 2, "med": 2}


def test_standardmal_utan_och_med_sekretessprovning(c):
    assert svc.mal_dagar(c) == {"utan": 0, "med": 2}
    nu = tid("2027-06-24T10:00:00")  # torsdag före midsommar
    bid, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=nu)
    assert tidsmal(c, bid) == "2027-06-24T23:59:59+02:00"  # samma arbetsdag
    h = handling(c, ["OSL 23:2 st.2"])
    svc.begaran_lagg_till(c, bid, [h])  # en sekretessmarkerad handling: längre mål, över midsommarafton och helgen
    assert tidsmal(c, bid) == "2027-06-29T23:59:59+02:00"
    svc.begaran_ta_bort(c, bid, h)
    assert tidsmal(c, bid) == "2027-06-24T23:59:59+02:00"


def test_begaran_skapad_pa_lordag_raknas_fran_nasta_arbetsdag(c):
    bid, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-26T09:00:00"))
    assert tidsmal(c, bid).startswith("2027-06-28T23:59:59")


def test_skapa_med_handling_ids_far_langa_malet_direkt(c):
    h = handling(c, ["OSL 21:1"])
    bid, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-03-25T09:00:00"), handling_ids=[h])
    assert tidsmal(c, bid).startswith("2027-03-31T23:59:59")  # 2 arbetsdagar över långfredag, helg och annandag påsk


def test_malet_byts_nar_maskning_paborjas_och_tillbaka(c):
    bid, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-02T09:00:00"))  # onsdag
    h = handling(c)
    svc.begaran_lagg_till(c, bid, [h])
    assert tidsmal(c, bid).startswith("2027-06-02T23:59:59")
    fil = c.execute("INSERT INTO fil (handling_id, sha256, mime, roll, skapad_at) VALUES (?, 'x', 'application/pdf', 'ORIGINAL', 'nu')",
                    (h,)).lastrowid
    c.execute("INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status) "
              "VALUES (?, 0, 1, 1, 5, 5, 'OSL 23:2 st.2', 'ANVANDARE', 'FORSLAG')", (fil,))
    assert svc.begaran_behover_sekretessprovning(c, bid)
    svc.begaran_tidsmal_uppdatera_for_fil(c, fil)
    assert tidsmal(c, bid).startswith("2027-06-04T23:59:59")  # 2 arbetsdagar efter onsdag
    c.execute("UPDATE maskning SET status = 'BORTTAGEN'")
    svc.begaran_tidsmal_uppdatera_for_fil(c, fil)
    assert tidsmal(c, bid).startswith("2027-06-02T23:59:59")
    # Ändringarna loggas.
    efter = [json.loads(r[0])["tidsmal_at"] for r in c.execute(
        "SELECT efter FROM audit_logg WHERE tabell = 'begaran' AND rad_id = ? AND efter LIKE '%tidsmal_at%'", (str(bid),))]
    assert efter[-2:] == ["2027-06-04T23:59:59+02:00", "2027-06-02T23:59:59+02:00"]


def test_sekretessmarkering_pa_handlingen_andras_efter_att_den_lagts_till(c):
    bid, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-02T09:00:00"))
    h = handling(c)
    svc.begaran_lagg_till(c, bid, [h])
    c.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 21:1\"]' WHERE id = ?", (h,))
    svc.begaran_tidsmal_uppdatera_for_handling(c, h)
    assert tidsmal(c, bid).startswith("2027-06-04")


def test_klar_och_gdpr_begaran_andras_inte(c):
    nu = tid("2027-06-02T09:00:00")
    klar, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=nu)
    gdpr, _ = svc.begaran_skapa(c, text="Utdrag", kanal="MEJL", typ="GDPR", now=nu)
    fore = {b: tidsmal(c, b) for b in (klar, gdpr)}
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD' WHERE id = ?", (klar,))
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_utan_sekretess_dagar', '3')")
    svc.tidsmal_uppdatera_alla_oppna(c)
    assert tidsmal(c, klar) == fore[klar], "en klar begäran behåller sitt tidsmål"
    assert tidsmal(c, gdpr) == fore[gdpr], "GDPR har en månad"
    ny, _ = svc.begaran_skapa(c, text="Ny", kanal="MEJL", typ="TF", now=nu)
    assert tidsmal(c, ny).startswith("2027-06-07T23:59:59")  # tre arbetsdagar efter onsdag


def test_ogiltigt_mal_i_installningarna_ger_standard(c):
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_utan_sekretess_dagar', 'abc')")
    c.execute("INSERT INTO installning (nyckel, varde) VALUES ('mal_med_sekretess_dagar', '99')")
    assert svc.mal_dagar(c) == {"utan": 2, "med": 2}


def test_tidsandel_raknar_bara_arbetsdagar():
    # Fredag 15.00, mål tisdag kväll: 9 + 24 + 24 arbetstimmar. Måndag 12.00 har 21 av 57 timmar gått (inte två tredjedelar).
    m, mal = tid("2027-06-04T15:00:00"), tid("2027-06-08T23:59:59")
    assert svc.tidsandel(m, mal, tid("2027-06-07T12:00:00")) == pytest.approx(0.37, abs=0.02)
    assert svc.tidsandel(m, mal, tid("2027-06-05T12:00:00")) == pytest.approx(9 / 57, abs=0.01)  # lördag: ingen tid går
    assert svc.tidsandel(m, mal, tid("2027-06-09T00:00:00")) == 1.0


def test_paminnelser_foljer_arbetsdagarna():
    # Brickan säger hur lång tid som är kvar i arbetsdagar, inte bara "I tid" (användaren 2026-10-08).
    from diarium.guide import _tid
    from diarium.ui import begaran_rad
    b = {"mottagen_at": "2027-06-04T08:00:00+02:00", "tidsmal_at": "2027-06-04T23:59:59+02:00"}  # fredag, samma dag
    for nu, ratt, klass in (("2027-06-04T09:00:00", "Senast i dag", "tidsmal-gul"),
                            ("2027-06-04T21:00:00", "Senast i dag", "tidsmal-gul"),
                            ("2027-06-07T00:00:01", "Försenad 1 arbetsdag", "tidsmal-rod")):  # helgen räknas inte
        assert _tid(dict(b), tid(nu))[0] == ratt, nu
        r = begaran_rad({**b, "status": "NY"}, tid(nu))
        assert r["tidsmal_text"] == ratt and r["tidsmal_klass"] == klass
    # Fredag 15.00 med mål tisdag: på fredagen är det 2 arbetsdagar kvar, måndag 1, tisdag sista dagen.
    b2 = {"mottagen_at": "2027-06-04T15:00:00+02:00", "tidsmal_at": "2027-06-08T23:59:59+02:00"}
    assert _tid(dict(b2), tid("2027-06-04T16:00:00"))[:3] == ("2 arbetsdagar kvar", 2, "ok")
    assert _tid(dict(b2), tid("2027-06-07T12:00:00"))[0] == "1 arbetsdag kvar"
    assert _tid(dict(b2), tid("2027-06-08T12:00:00"))[:3] == ("Senast i dag", 1, "varning")
    assert _tid(dict(b2), tid("2027-06-10T12:00:00"))[:3] == ("Försenad 2 arbetsdagar", 0, "fel")
    # Äldre begäran med klockslag som tidsmål fungerar som förut.
    gammal = {"mottagen_at": "2027-06-02T10:00:00+02:00", "tidsmal_at": "2027-06-03T10:00:00+02:00"}
    assert _tid(dict(gammal), tid("2027-06-02T11:00:00"))[0] == "1 arbetsdag kvar"
    assert _tid(dict(gammal), tid("2027-06-03T11:00:00"))[0] == "Försenad"


def test_aldre_tidsmal_utan_tidszon_fungerar():
    from diarium.guide import _tid
    b = {"mottagen_at": "2027-01-01", "tidsmal_at": "2027-01-02"}
    assert _tid(b, tid("2020-01-01T00:00:00"))[0].endswith("arbetsdagar kvar")
    assert _tid(b, tid("2027-02-01T00:00:00"))[0].startswith("Försenad")


# --- Inställningar -------------------------------------------------------------------------------------------------

def test_tidsmal_i_installningar_sparas_och_loggas(env):
    client, db = env
    logga_in(client, "ADMIN")
    html = client.get("/installningar").text
    for text in ("Mål utan sekretessprövning", "Mål med sekretessprövning", "samma arbetsdag",
                 "29 kap. 16 a § skollagen", "2 kap. 15–16 §§ tryckfrihetsförordningen", "skolans egna mål"):
        assert text in html, text
    soup = BeautifulSoup(html, "html.parser")
    assert soup.find("input", id="mal_utan_sekretess_dagar")["value"] == "2"
    assert soup.find("input", id="mal_med_sekretess_dagar")["value"] == "2"
    r = _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": "1", "mal_med_sekretess_dagar": "4"})
    assert r.status_code == 200 and "Sparat" in r.text, r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'") == "1"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mal_med_sekretess_dagar'") == "4"
    c = sqlite3.connect(db)
    try:
        logg = c.execute("SELECT fore, efter FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'mal_med_sekretess_dagar'").fetchall()
    finally:
        c.close()
    assert logg == [(None, "4")]
    soup = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert soup.find("input", id="mal_utan_sekretess_dagar")["value"] == "1"
    # Fel värde: felet visas vid fältet och inget sparas.
    for fel in ("abc", "-1", "31", "1.5", "²", "٣", "9" * 5000):  # också andra "siffror" som isdigit() godtar (inte 500)
        r = _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": fel})
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "mal_utan_sekretess_dagar", fel
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'") == "1"
    # Tomt värde: standardvärdet gäller igen.
    r = _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": ""})
    assert r.status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'") == 0


def test_nya_mal_raknar_om_oppna_begaran_men_inte_klara(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = '2027-02-02T10:00:00+01:00' WHERE id = 1")
    c.commit()
    klar = c.execute("SELECT tidsmal_at FROM begaran WHERE id = 1").fetchone()[0]
    c.close()
    r = _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": "5", "mal_med_sekretess_dagar": "10"})
    assert r.status_code == 200
    c = sqlite3.connect(db)
    try:
        assert c.execute("SELECT tidsmal_at FROM begaran WHERE id = 1").fetchone()[0] == klar
        ny = c.execute("SELECT mottagen_at, tidsmal_at FROM begaran WHERE id = 3").fetchone()
    finally:
        c.close()
    mottagen = datetime.fromisoformat(ny[0]).astimezone(STHLM)
    # Begäran 3 har en sekretessmarkerad handling: det längre målet, 10 arbetsdagar efter mottagandet.
    assert datetime.fromisoformat(ny[1]).date() == svc.arbetsdagar_fram(mottagen.date(), 10)


def test_sidor_visar_tidsmalet_som_datum(env):
    client, db = env
    logga_in(client, "ADMIN")
    for url in ("/begaran", "/begaran/1", "/beslut"):
        html = client.get(url).text
        assert "23:59" not in html, url
    assert "Klart senast" in client.get("/begaran/1").text


# --- Påminnelse till anonym sökande --------------------------------------------------------------------------------

def _anonym(db, bid, sokande=None, kontakt=None):
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET sokande = ?, sokande_kontakt = ? WHERE id = ?", (sokande, kontakt, bid))
    c.commit()
    c.close()


def test_anonym_paminnelse_bara_nar_den_behovs(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    # Begäran 3 har en sekretessmarkerad handling och en sökande som är känd: ingen påminnelse.
    assert "Sökanden är anonym" not in client.get("/beslut/3").text
    _anonym(db, 3)  # anonym
    html = client.get("/beslut/3").text
    assert "Sökanden är anonym. Pröva sekretessen som om uppgifterna lämnas till vem som helst." in html
    assert "Fråga frivilligt inför prövning" in html
    soup = BeautifulSoup(html, "html.parser")
    mall = soup.select_one("textarea[id^=fraga-prov-]").get_text()
    assert "Du har rätt att vara anonym" in mall and "{{" not in mall and "Hej," in mall
    # Namn eller kontaktuppgift: sökanden är inte anonym.
    _anonym(db, 3, kontakt="anna@example.se")
    assert "Sökanden är anonym" not in client.get("/beslut/3").text
    # Anonym men utan sekretess (ingen markering, ingen maskning): ingen påminnelse.
    _anonym(db, 3)
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran_handling SET status = 'OFFENTLIG' WHERE begaran_id = 3")
    c.execute("UPDATE handling SET sekretess_lagrum = NULL WHERE id IN (SELECT handling_id FROM begaran_handling WHERE begaran_id = 3)")
    c.execute("UPDATE maskning SET status = 'BORTTAGEN'")
    c.commit()
    c.close()
    assert "Sökanden är anonym" not in client.get("/beslut/3").text


# --- Beslutet: Skäl och Skolans överväganden -----------------------------------------------------------------------

def test_beslut_har_skal_och_skolans_overvaganden(env):
    client, db = env
    mid = rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1")  # Ändrat medvetet (analysen 2026-11-02, 1.3, godkänd av användaren 2026-11-03): seeden har också en godkänd maskning utan begäran; här behövs begärans förslag.
    bid = fatta(client, 3, "DELVIS_AVSLAG", BF, [mid], filer(db, 3), ["OSL 23:2 st.2"],
                "Vi har vägt elevens skydd mot allmänhetens insyn och funnit att namnet måste döljas.")
    t = beslutstext(client, bid, BF)
    inga_rester(t)
    assert t.index("Skäl") < t.index("Skolans överväganden") < t.index("Så överklagar du")
    assert "Vi har vägt elevens skydd mot allmänhetens insyn" in t.split("Skolans överväganden", 1)[1]
    assert "Vi har vägt elevens skydd" not in t.split("Skolans överväganden", 1)[0], "överväganden hör inte till skälen"
    assert "Kammarrätten i Stockholm" in t
    c = sqlite3.connect(db)
    try:
        assert "Vi har vägt" in c.execute("SELECT motivering FROM beslut WHERE id = ?", (bid,)).fetchone()[0]
    finally:
        c.close()


def test_avslag_utan_overvaganden_nekas_men_utlamnande_gar_bra(env):
    client, db = env
    r = client.post("/api/begaran/3/beslut", headers=BF, json={
        "typ": "AVSLAG", "fil_ids": [], "maskning_ids": [], "lagrum": ["OSL 23:2 st.2"], "motivering": "  ",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "motivering", r.text
    assert "överväganden" in r.json()["detail"]


def test_alla_avslagsmallar_har_skal_och_overvaganden():
    from diarium.katalog import ladda_mallar
    mallar = {k: v for k, v in ladda_mallar().items() if k.startswith(("beslut_avslag_", "beslut_delvis_avslag"))}
    assert len(mallar) >= 14
    for k, m in mallar.items():
        assert "## Skäl" in m["text"], k
        assert "## Skolans överväganden\n{{skolans_overvaganden}}" in m["text"], k
        assert "skolans_overvaganden" in m["variabler"] and "{{skadeprovning}}" not in m["text"], k
        assert m["text"].index("## Skäl") < m["text"].index("## Skolans överväganden") < m["text"].index("{{besvarshanvisning}}"), k


# --- Rutinen och ordlistan -----------------------------------------------------------------------------------------

def test_rutinen_och_ordlistan_visas(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/hjalp/dokument/rutin_begaran")
    assert r.status_code == 200
    for text in ("Rutin: begäran om allmän handling", "lärare", "Skolans överväganden", "Besvärshänvisning",
                 "Rättidsprövning", "korshänvisning", "rekommenderat brev med mottagningsbevis", "mot legitimation",
                 "som om uppgifterna lämnas till vem som helst", "samma arbetsdag", "2 arbetsdagar",
                 "6 kap. 7–8 §§ OSL"):
        assert text in r.text, text
    assert "[kontrollera" not in r.text  # inga juristanteckningar i texten (användaren 2026-10-17)
    assert "säker länk" not in r.text and "läsa dem på plats efter legitimationskontroll" in r.text, "sekretess skickas aldrig med länk"
    assert "Tjänstemannaprövning" not in r.text.split("Steg", 1)[1].split("Om beslutet överklagas")[0], "ingen tjänstemannaprövning i stegen"
    # Målen i rutinen följer inställningarna.
    _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": "1", "mal_med_sekretess_dagar": "3"})
    r = client.get("/hjalp/dokument/rutin_begaran")
    assert "1 arbetsdag." in r.text and "3 arbetsdagar" in r.text
    # Länk till rutinen från sidorna där begäran hanteras.
    for url in ("/begaran/1", beslut_url(db)):
        assert "/hjalp/dokument/rutin_begaran" in client.get(url).text, url
    assert "/hjalp/dokument/rutin_begaran" not in client.get("/installningar").text


def test_ordlistan_har_nya_begrepp(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/wiki/begrepp")
    assert r.status_code == 200
    for ankare, rubrik in (("rattidsprovning", "Rättidsprövning"), ("korshanvisning", "Korshänvisning"),
                           ("ombud", "Ombud och fullmakt"), ("mottagningsbevis", "Mottagningsbevis"),
                           ("utlamnandearende", "Utlämnandeärende"), ("besvarshanvisning", "Besvärshänvisning"),
                           ("yttrande", "Yttrande"), ("avvisning", "Avvisning"),
                           ("tjanstemannaprovning", "Tjänstemannaprövning")):
        assert f'id="{ankare}"' in r.text and rubrik in r.text, rubrik
    assert "beslutar direkt" in r.text and "begäran" in r.text
