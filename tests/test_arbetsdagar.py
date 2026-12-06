"""Arbetsdagar, skolans tidsmål i arbetsdagar, påminnelsen till anonym sökande och beslutets Skolans överväganden."""
import json
import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from bs4 import BeautifulSoup

from diarium import service as svc
from diarium.db import connect
from test_autospara import _post
from test_beslut_dokument import BF, beslutstext, fatta, filer, inga_rester
from test_ui_flows import beslut_url, env, logga_in, rader  # noqa: F401

STHLM = ZoneInfo("Europe/Stockholm")


def tid(s):
    return datetime.fromisoformat(s).replace(tzinfo=STHLM)


def _handling(c, sekretess=None):
    return c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning, sekretess_lagrum) "
                     "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-02-01T10:00:00', 'Protokoll', ?)",
                     (json.dumps(sekretess) if sekretess else None,)).lastrowid


def _tidsmal(c, bid):
    return c.execute("SELECT tidsmal_at FROM begaran WHERE id = ?", (bid,)).fetchone()[0]


def _anonym(db, bid, sokande=None, kontakt=None):
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET sokande = ?, sokande_kontakt = ? WHERE id = ?", (sokande, kontakt, bid))
    c.commit()
    c.close()


def test_helgdagar_arbetsdagar_tidsandel_paminnelser_och_avslagsmallar():
    """Samlar alla rena enhetskontroller för påsk/helgdagar, arbetsdagar, tidsandel, påminnelser och avslagsmallar."""
    from diarium.guide import _tid
    from diarium.katalog import ladda_mallar
    from diarium.ui import begaran_rad

    # Påskdagen 2026–2031.
    for ar, pask in ((2026, "2026-04-05"), (2027, "2027-03-28"), (2028, "2028-04-16"),
                     (2029, "2029-04-01"), (2030, "2030-04-21"), (2031, "2031-04-13")):
        assert svc.pask_dag(ar) == date.fromisoformat(pask), ar

    # Svenska helgdagar 2027 + rörliga 2028–2031.
    h27 = svc.svenska_helgdagar(2027)
    for datum, namn in (("2027-01-01", "Nyårsdagen"), ("2027-01-06", "Trettondedag jul"), ("2027-03-26", "Långfredagen"),
                        ("2027-03-28", "Påskdagen"), ("2027-03-29", "Annandag påsk"), ("2027-05-01", "Första maj"),
                        ("2027-05-06", "Kristi himmelsfärdsdag"), ("2027-06-06", "Sveriges nationaldag"),
                        ("2027-06-25", "Midsommarafton"), ("2027-06-26", "Midsommardagen"),
                        ("2027-11-06", "Alla helgons dag"), ("2027-12-24", "Julafton"), ("2027-12-25", "Juldagen"),
                        ("2027-12-26", "Annandag jul"), ("2027-12-31", "Nyårsafton")):
        assert h27.get(date.fromisoformat(datum)) == namn, (datum, namn)
    for ar, afton, helgon, kristi in (
            (2028, "2028-06-23", "2028-11-04", "2028-05-25"), (2029, "2029-06-22", "2029-11-03", "2029-05-10"),
            (2030, "2030-06-21", "2030-11-02", "2030-05-30"), (2031, "2031-06-20", "2031-11-01", "2031-05-22")):
        namn_k = {v: k for k, v in svc.svenska_helgdagar(ar).items()}
        assert namn_k["Midsommarafton"] == date.fromisoformat(afton) and namn_k["Midsommarafton"].weekday() == 4
        assert namn_k["Midsommardagen"] == date.fromisoformat(afton).replace(day=date.fromisoformat(afton).day + 1)
        assert namn_k["Alla helgons dag"] == date.fromisoformat(helgon) and namn_k["Alla helgons dag"].weekday() == 5
        assert namn_k["Kristi himmelsfärdsdag"] == date.fromisoformat(kristi) and namn_k["Kristi himmelsfärdsdag"].weekday() == 3

    # ar_arbetsdag & arbetsdagar_fram.
    assert svc.ar_arbetsdag(date(2027, 6, 24)) and svc.ar_arbetsdag(datetime(2027, 6, 24, 15, 0)) and svc.ar_arbetsdag(date(2028, 1, 3))
    for ledig in (date(2027, 6, 25), date(2027, 6, 26), date(2027, 6, 27), date(2027, 3, 26), date(2027, 3, 29), date(2027, 12, 31)):
        assert not svc.ar_arbetsdag(ledig), ledig
    f = svc.arbetsdagar_fram
    assert f(date(2027, 6, 23), 0) == date(2027, 6, 23) and f(date(2027, 6, 26), 0) == date(2027, 6, 28)
    assert f(date(2027, 6, 24), 1) == date(2027, 6, 28) and f(date(2027, 6, 24), 2) == date(2027, 6, 29)
    assert f(date(2028, 6, 22), 2) == date(2028, 6, 27) and f(date(2027, 3, 25), 1) == date(2027, 3, 30)
    assert f(datetime(2027, 6, 4, 15, 0), 2) == date(2027, 6, 8) and f(date(2027, 12, 23), 1) == date(2027, 12, 27)

    # tidsandel & påminnelser.
    m, mal = tid("2027-06-04T15:00:00"), tid("2027-06-08T23:59:59")
    assert svc.tidsandel(m, mal, tid("2027-06-07T12:00:00")) == pytest.approx(0.37, abs=0.02)
    assert svc.tidsandel(m, mal, tid("2027-06-05T12:00:00")) == pytest.approx(9 / 57, abs=0.01)
    assert svc.tidsandel(m, mal, tid("2027-06-09T00:00:00")) == 1.0
    b = {"mottagen_at": "2027-06-04T08:00:00+02:00", "tidsmal_at": "2027-06-04T23:59:59+02:00"}
    for nu, ratt, klass in (("2027-06-04T09:00:00", "Senast i dag", "tidsmal-gul"),
                            ("2027-06-04T21:00:00", "Senast i dag", "tidsmal-gul"),
                            ("2027-06-07T00:00:01", "Försenad 1 arbetsdag", "tidsmal-rod")):
        assert _tid(dict(b), tid(nu))[0] == ratt
        r = begaran_rad({**b, "status": "NY"}, tid(nu))
        assert r["tidsmal_text"] == ratt and r["tidsmal_klass"] == klass
    b2 = {"mottagen_at": "2027-06-04T15:00:00+02:00", "tidsmal_at": "2027-06-08T23:59:59+02:00"}
    assert _tid(dict(b2), tid("2027-06-04T16:00:00"))[:3] == ("2 arbetsdagar kvar", 2, "ok")
    assert _tid(dict(b2), tid("2027-06-07T12:00:00"))[0] == "1 arbetsdag kvar"
    assert _tid(dict(b2), tid("2027-06-08T12:00:00"))[:3] == ("Senast i dag", 1, "varning")
    assert _tid(dict(b2), tid("2027-06-10T12:00:00"))[:3] == ("Försenad 2 arbetsdagar", 0, "fel")
    gammal = {"mottagen_at": "2027-06-02T10:00:00+02:00", "tidsmal_at": "2027-06-03T10:00:00+02:00"}
    assert _tid(dict(gammal), tid("2027-06-02T11:00:00"))[0] == "1 arbetsdag kvar"
    assert _tid(dict(gammal), tid("2027-06-03T11:00:00"))[0] == "Försenad"
    utan_tz = {"mottagen_at": "2027-01-01", "tidsmal_at": "2027-01-02"}
    assert _tid(utan_tz, tid("2020-01-01T00:00:00"))[0].endswith("arbetsdagar kvar")
    assert _tid(utan_tz, tid("2027-02-01T00:00:00"))[0].startswith("Försenad")

    # Avslagsmallar har Skäl + Skolans överväganden före besvärshänvisning.
    mallar = {k: v for k, v in ladda_mallar().items() if k.startswith(("beslut_avslag_", "beslut_delvis_avslag"))}
    assert len(mallar) >= 14
    for k, ml in mallar.items():
        assert "## Skäl" in ml["text"] and "## Skolans överväganden\n{{skolans_overvaganden}}" in ml["text"], k
        assert "skolans_overvaganden" in ml["variabler"] and "{{skadeprovning}}" not in ml["text"], k
        assert ml["text"].index("## Skäl") < ml["text"].index("## Skolans överväganden") < ml["text"].index("{{besvarshanvisning}}"), k


def test_tidsmal_databaslogik(tmp_path):
    """Samlar alla databasprov för mal_dagar, sekretessprövning, maskning, lördag, klar/GDPR och ogiltiga värden."""
    c = connect(str(tmp_path / "d.db"))
    c.row_factory = sqlite3.Row
    try:
        # Standard är 2 arbetsdagar för båda.
        assert svc.mal_dagar(c) == {"utan": 2, "med": 2}
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_utan_sekretess_dagar', '0')")
        assert svc.mal_dagar(c) == {"utan": 0, "med": 2}

        # Standardmål utan/med sekretessprövning, lägga till & ta bort handling.
        bid1, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-24T10:00:00"))
        assert _tidsmal(c, bid1) == "2027-06-24T23:59:59+02:00"
        h1 = _handling(c, ["OSL 23:2 st.2"])
        svc.begaran_lagg_till(c, bid1, [h1])
        assert _tidsmal(c, bid1) == "2027-06-29T23:59:59+02:00"
        svc.begaran_ta_bort(c, bid1, h1)
        assert _tidsmal(c, bid1) == "2027-06-24T23:59:59+02:00"

        # Lördag -> nästa arbetsdag; handling_ids vid skapande -> långa målet direkt.
        bid_lor, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-26T09:00:00"))
        assert _tidsmal(c, bid_lor).startswith("2027-06-28T23:59:59")
        h_s = _handling(c, ["OSL 21:1"])
        bid_dir, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-03-25T09:00:00"), handling_ids=[h_s])
        assert _tidsmal(c, bid_dir).startswith("2027-03-31T23:59:59")

        # Maskning påbörjas/tas bort + loggning + ändrad sekretessmarkering efter tillägg.
        bid_m, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-02T09:00:00"))
        hm = _handling(c)
        svc.begaran_lagg_till(c, bid_m, [hm])
        assert _tidsmal(c, bid_m).startswith("2027-06-02T23:59:59")
        fil = c.execute("INSERT INTO fil (handling_id, sha256, mime, roll, skapad_at) VALUES (?, 'x', 'application/pdf', 'ORIGINAL', 'nu')", (hm,)).lastrowid
        c.execute("INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status) VALUES (?, 0, 1, 1, 5, 5, 'OSL 23:2 st.2', 'ANVANDARE', 'FORSLAG')", (fil,))
        assert svc.begaran_behover_sekretessprovning(c, bid_m)
        svc.begaran_tidsmal_uppdatera_for_fil(c, fil)
        assert _tidsmal(c, bid_m).startswith("2027-06-04T23:59:59")
        c.execute("UPDATE maskning SET status = 'BORTTAGEN'")
        svc.begaran_tidsmal_uppdatera_for_fil(c, fil)
        assert _tidsmal(c, bid_m).startswith("2027-06-02T23:59:59")
        efter = [json.loads(r[0])["tidsmal_at"] for r in c.execute(
            "SELECT efter FROM audit_logg WHERE tabell = 'begaran' AND rad_id = ? AND efter LIKE '%tidsmal_at%'", (str(bid_m),))]
        assert efter[-2:] == ["2027-06-04T23:59:59+02:00", "2027-06-02T23:59:59+02:00"]

        bid_h, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=tid("2027-06-02T09:00:00"))
        hh = _handling(c)
        svc.begaran_lagg_till(c, bid_h, [hh])
        c.execute("UPDATE handling SET sekretess_lagrum = '[\"OSL 21:1\"]' WHERE id = ?", (hh,))
        svc.begaran_tidsmal_uppdatera_for_handling(c, hh)
        assert _tidsmal(c, bid_h).startswith("2027-06-04")

        # Klar och GDPR ändras inte när inställningen ändras.
        nu = tid("2027-06-02T09:00:00")
        klar, _ = svc.begaran_skapa(c, text="Begäran", kanal="MEJL", typ="TF", now=nu)
        gdpr, _ = svc.begaran_skapa(c, text="Utdrag", kanal="MEJL", typ="GDPR", now=nu)
        fore = {b: _tidsmal(c, b) for b in (klar, gdpr)}
        c.execute("UPDATE begaran SET status = 'EXPEDIERAD' WHERE id = ?", (klar,))
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_utan_sekretess_dagar', '3')")
        svc.tidsmal_uppdatera_alla_oppna(c)
        assert _tidsmal(c, klar) == fore[klar] and _tidsmal(c, gdpr) == fore[gdpr]
        ny, _ = svc.begaran_skapa(c, text="Ny", kanal="MEJL", typ="TF", now=nu)
        assert _tidsmal(c, ny).startswith("2027-06-07T23:59:59")

        # Ogiltiga värden i inställningarna ger standard.
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_utan_sekretess_dagar', 'abc')")
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('mal_med_sekretess_dagar', '99')")
        assert svc.mal_dagar(c) == {"utan": 2, "med": 2}
    finally:
        c.close()


def test_tidsmal_installningar_sidor_rutin_och_ordlista(env):
    """Inställningar, tidsmål på sidor, rutin, ordlista och omräkning av öppna (men inte klara) begäranden."""
    client, db = env
    logga_in(client, "ADMIN")

    # 1. Sidor visar tidsmålet som datum utan 23:59; ordlistan har begreppen; rutinen har standardtext.
    for url in ("/begaran", "/begaran/1", "/beslut"):
        assert "23:59" not in client.get(url).text, url
    assert "Klart senast" in client.get("/begaran/1").text
    r_ord = client.get("/wiki/begrepp")
    assert r_ord.status_code == 200 and "beslutar direkt" in r_ord.text and "begäran" in r_ord.text
    for ankare, rubrik in (("rattidsprovning", "Rättidsprövning"), ("korshanvisning", "Korshänvisning"),
                           ("ombud", "Ombud och fullmakt"), ("mottagningsbevis", "Mottagningsbevis"),
                           ("utlamnandearende", "Utlämnandeärende"), ("besvarshanvisning", "Besvärshänvisning"),
                           ("yttrande", "Yttrande"), ("avvisning", "Avvisning"),
                           ("tjanstemannaprovning", "Tjänstemannaprövning")):
        assert f'id="{ankare}"' in r_ord.text and rubrik in r_ord.text, rubrik
    r_rut = client.get("/hjalp/dokument/rutin_begaran")
    assert r_rut.status_code == 200 and "[kontrollera" not in r_rut.text
    assert "säker länk" not in r_rut.text and "läsa dem på plats efter legitimationskontroll" in r_rut.text
    assert "Tjänstemannaprövning" not in r_rut.text.split("Steg", 1)[1].split("Om beslutet överklagas")[0]
    for text in ("Rutin: begäran om allmän handling", "lärare", "Skolans överväganden", "Besvärshänvisning",
                 "Rättidsprövning", "korshänvisning", "rekommenderat brev med mottagningsbevis", "mot legitimation",
                 "som om uppgifterna lämnas till vem som helst", "samma arbetsdag", "2 arbetsdagar", "6 kap. 7–8 §§ OSL"):
        assert text in r_rut.text, text
    for url in ("/begaran/1", beslut_url(db)):
        assert "/hjalp/dokument/rutin_begaran" in client.get(url).text, url

    # 2. Inställningar: standard 2/2, spara 1/4, audit_logg, felaktiga värden 400, tomt värde återställer.
    html = client.get("/installningar").text
    assert "/hjalp/dokument/rutin_begaran" not in html
    for text in ("Mål utan sekretessprövning", "Mål med sekretessprövning", "samma arbetsdag",
                 "29 kap. 16 a § skollagen", "2 kap. 15–16 §§ tryckfrihetsförordningen", "skolans egna mål"):
        assert text in html, text
    soup = BeautifulSoup(html, "html.parser")
    assert soup.find("input", id="mal_utan_sekretess_dagar")["value"] == "2"
    assert soup.find("input", id="mal_med_sekretess_dagar")["value"] == "2"
    r = _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": "1", "mal_med_sekretess_dagar": "4"})
    assert r.status_code == 200 and "Sparat" in r.text
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'") == "1"
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mal_med_sekretess_dagar'") == "4"
    c = sqlite3.connect(db)
    assert c.execute("SELECT fore, efter FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'mal_med_sekretess_dagar'").fetchall() == [(None, "4")]
    c.close()
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").find("input", id="mal_utan_sekretess_dagar")["value"] == "1"
    for fel in ("abc", "-1", "31", "1.5", "²", "٣", "9" * 5000):
        r_f = _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": fel})
        assert r_f.status_code == 400 and r_f.headers.get("X-Fel-Falt") == "mal_utan_sekretess_dagar", fel
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'") == "1"
    assert _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": ""}).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'mal_utan_sekretess_dagar'") == 0

    # 3. Rutinen följer ändrade inställningar; nya mål räknar om öppna begäranden men inte klara.
    _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": "1", "mal_med_sekretess_dagar": "3"})
    r_rut2 = client.get("/hjalp/dokument/rutin_begaran")
    assert "1 arbetsdag." in r_rut2.text and "3 arbetsdagar" in r_rut2.text

    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET status = 'EXPEDIERAD', expedierad_at = '2027-02-02T10:00:00+01:00' WHERE id = 1")
    c.commit()
    klar = c.execute("SELECT tidsmal_at FROM begaran WHERE id = 1").fetchone()[0]
    c.close()
    assert _post(client, "/api/installningar/uppgifter", {"mal_utan_sekretess_dagar": "5", "mal_med_sekretess_dagar": "10"}).status_code == 200
    c = sqlite3.connect(db)
    assert c.execute("SELECT tidsmal_at FROM begaran WHERE id = 1").fetchone()[0] == klar
    ny = c.execute("SELECT mottagen_at, tidsmal_at FROM begaran WHERE id = 3").fetchone()
    c.close()
    assert datetime.fromisoformat(ny[1]).date() == svc.arbetsdagar_fram(datetime.fromisoformat(ny[0]).astimezone(STHLM).date(), 10)


def test_anonym_paminnelse_bara_nar_den_behovs(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert "Sökanden är anonym" not in client.get("/beslut/3").text
    _anonym(db, 3)
    html = client.get("/beslut/3").text
    assert "Sökanden är anonym. Pröva sekretessen som om uppgifterna lämnas till vem som helst." in html
    assert "Fråga frivilligt inför prövning" in html
    mall = BeautifulSoup(html, "html.parser").select_one("textarea[id^=fraga-prov-]").get_text()
    assert "Du har rätt att vara anonym" in mall and "{{" not in mall and "Hej," in mall
    _anonym(db, 3, kontakt="anna@example.se")
    assert "Sökanden är anonym" not in client.get("/beslut/3").text
    _anonym(db, 3)
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran_handling SET status = 'OFFENTLIG' WHERE begaran_id = 3")
    c.execute("UPDATE handling SET sekretess_lagrum = NULL WHERE id IN (SELECT handling_id FROM begaran_handling WHERE begaran_id = 3)")
    c.execute("UPDATE maskning SET status = 'BORTTAGEN'")
    c.commit(); c.close()
    assert "Sökanden är anonym" not in client.get("/beslut/3").text


def test_beslut_overvaganden_kravs_och_visas(env):
    """Avslag utan överväganden nekas (400); delvis avslag sätter Skäl före Skolans överväganden före besvärshänvisning."""
    client, db = env
    r = client.post("/api/begaran/3/beslut", headers=BF, json={
        "typ": "AVSLAG", "fil_ids": [], "maskning_ids": [], "lagrum": ["OSL 23:2 st.2"], "motivering": "  ",
        "checklista": {"andra_system": True, "lagrum_varje_ruta": True, "resten_lamnas_ut": True}})
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "motivering" and "överväganden" in r.json()["detail"]

    mid = rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id LIMIT 1")
    bid = fatta(client, 3, "DELVIS_AVSLAG", BF, [mid], filer(db, 3), ["OSL 23:2 st.2"],
                "Vi har vägt elevens skydd mot allmänhetens insyn och funnit att namnet måste döljas.")
    t = beslutstext(client, bid, BF)
    inga_rester(t)
    assert t.index("Skäl") < t.index("Skolans överväganden") < t.index("Så överklagar du")
    assert "Vi har vägt elevens skydd mot allmänhetens insyn" in t.split("Skolans överväganden", 1)[1]
    assert "Vi har vägt elevens skydd" not in t.split("Skolans överväganden", 1)[0]
    assert "Kammarrätten i Stockholm" in t
    assert "Vi har vägt" in rader(db, f"SELECT motivering FROM beslut WHERE id = {bid}")
