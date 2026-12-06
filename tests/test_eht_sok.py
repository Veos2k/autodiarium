"""Sökning i EHT-portalen (/eht) och elevhälsans söksida (/eht/sok; tidigare test_eht_sok_sida.py).

Via HTTP (AGENTS.md T1), med fel roll (T3) och synlig text i rätt del av sidan (T4)."""
import os
import sqlite3
import sys
from urllib.parse import urlencode

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import (DELTAGARE_VAG, ELEV, UPPGIFT_VAG, cid, env, id_for_roll,  # noqa: E402,F401
                                logga_in, rader, skapa_elevarende)

RESULTAT = {"anteckning": "Utrett med samtal, åtgärder gjorda och uppföljda."}
ORD = "zebrafinkens"


def byt(client, roll):
    client.cookies.clear()
    return logga_in(client, roll)


def skapa(client, typ="ELEVHALSA", rubrik="Ett elevärende"):
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def stang(client, db, aid):
    eva = id_for_roll(db, "EHT")
    for (uid,) in sqlite3.connect(db).execute(
            "SELECT id FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ?", (aid, eva)):
        assert client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client)).status_code == 200
    assert client.post(f"/api/arenden/{aid}/avsluta", data=RESULTAT, headers=cid(client)).status_code == 200


def arenden_i_kortet(client, url="/eht"):
    r = client.get(url)
    assert r.status_code == 200, r.text[:200]
    kort = BeautifulSoup(r.text, "html.parser").find(id="arenden")
    assert kort is not None
    tabell = kort.find("table", id="eht-arenden")
    if tabell is None:
        return [], kort
    return [tr.find_all("td")[0].get_text(strip=True) for tr in tabell.find("tbody").find_all("tr")], kort


def sokad(client, **parametrar):
    return "/eht?" + urlencode(parametrar)


def _sok_sida(client, **p):
    r = client.get("/eht/sok", params=p)
    assert r.status_code == 200, r.text[:200]
    return BeautifulSoup(r.text, "html.parser")


def _fil(client, aid, text):
    r = client.post(f"/api/eht/arenden/{aid}/fil", headers=cid(client), data={"riktning": "UPPRATTAD"},
                    files={"fil": ("kartlaggning.txt", text.encode(), "text/plain")})
    assert r.status_code == 200, r.text[:200]
    return r.json()["handling_id"]


def test_eht_sokning_status_fritext_filter_och_sakerhet(env):
    """Samlar alla sök-, status-, filter-, escaping- och SQL-säkerhetskontroller på /eht på en gemensam bas."""
    client, db = env
    logga_in(client, "EHT")
    eva = id_for_roll(db, "EHT")

    stangt = skapa(client, rubrik="Ett avslutat ärende")
    stang(client, db, stangt)
    oppet = skapa(client, typ="ELEVHALSA", rubrik="Svart på nätet och NÄTVERKSPROBLEM")
    assert client.post(DELTAGARE_VAG.format(aid=oppet), data={"roll": "ELEV", "namn": ELEV}, headers=cid(client)).status_code == 200
    nr_stangt = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (stangt,))
    nr_oppet = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (oppet,))
    ar_oppet = rader(db, "SELECT substr(oppnad_at, 1, 4) FROM arende WHERE id = ?", (oppet,))

    # Standard (öppna), status=alla, status=avslutad och ?visa=alla.
    nrs, kort0 = arenden_i_kortet(client)
    assert nr_stangt not in nrs and nr_oppet in nrs
    assert kort0.find(id="arenden-rubrik").get_text(strip=True) == "Öppna elevärenden"
    assert "träff" not in kort0.get_text() and not kort0.find("a", string="Rensa sökningen")
    nrs_alla, _ = arenden_i_kortet(client, sokad(client, status="alla"))
    assert nr_stangt in nrs_alla and nr_oppet in nrs_alla and len(nrs_alla) >= 2
    nrs_avsl, _ = arenden_i_kortet(client, sokad(client, status="avslutad"))
    assert nr_stangt in nrs_avsl and nr_oppet not in nrs_avsl
    nrs_visa, kort_visa = arenden_i_kortet(client, "/eht?visa=alla")
    assert nr_stangt in nrs_visa and kort_visa.find("select", attrs={"name": "status"}).find("option", attrs={"value": "alla"}).has_attr("selected")

    # Fritext: rubrik, ärendenummer, deltagarnamn, skiftlägesokänslig + åäö, resultatrubrik, rensa, inga träffar.
    nrs_q, kort_q = arenden_i_kortet(client, sokad(client, q="svart på nätet"))
    assert nr_oppet in nrs_q and kort_q.find(id="arenden-rubrik").get_text(strip=True) == "Sökresultat"
    assert f"{len(nrs_q)} träff" in kort_q.get_text()
    rensa = kort_q.find("a", href="/eht")
    assert rensa and rensa.get_text(strip=True) == "Rensa sökningen"
    assert nr_oppet in arenden_i_kortet(client, sokad(client, q=nr_oppet))[0]
    assert nr_oppet in arenden_i_kortet(client, sokad(client, q="vera"))[0]
    assert nr_oppet in arenden_i_kortet(client, sokad(client, q=ELEV.upper()))[0]
    assert nr_oppet in arenden_i_kortet(client, sokad(client, q="nätverksproblem"))[0]
    assert nr_oppet not in arenden_i_kortet(client, sokad(client, q="något annat"))[0]
    nrs_tom, kort_tom = arenden_i_kortet(client, sokad(client, q="ingenstans"))
    assert nrs_tom == [] and "Inga elevärenden matchar sökningen." in kort_tom.get_text()

    # Jokertecken, XSS och SQL-injektion.
    for tecken in ("%", "_"):
        assert arenden_i_kortet(client, sokad(client, status="alla", q=tecken))[0] == []
    r_xss = client.get(sokad(client, q="<script>alert(1)</script>"))
    assert r_xss.status_code == 200 and "<script>alert(1)</script>" not in r_xss.text and "&lt;script&gt;" in r_xss.text
    for text in ("'", '"', "1 OR 1=1", "'; DROP TABLE arende; --"):
        assert arenden_i_kortet(client, sokad(client, q=text))[0] == [], text
    assert rader(db, "SELECT COUNT(*) FROM arende") >= 1

    # Filter: typ, år, ansvarig, ogiltiga filter och att valda värden står kvar.
    assert nr_oppet in arenden_i_kortet(client, sokad(client, typ="ELEVHALSA"))[0]
    assert nr_oppet not in arenden_i_kortet(client, sokad(client, typ="FRANVARO"))[0]
    assert nr_oppet in arenden_i_kortet(client, sokad(client, ar=ar_oppet))[0]
    assert nr_oppet not in arenden_i_kortet(client, sokad(client, ar="1999"))[0]
    assert nr_oppet in arenden_i_kortet(client, sokad(client, ansvarig=eva))[0]
    assert nr_oppet not in arenden_i_kortet(client, sokad(client, ansvarig=id_for_roll(db, "REVISOR")))[0]
    for url in ("/eht?typ=ARENDE", "/eht?ar=20xx", "/eht?ansvarig=abc", "/eht?status=vael", "/eht?q="):
        assert nr_oppet in arenden_i_kortet(client, url)[0], url
    r_val = client.get(sokad(client, q="svart", typ="ELEVHALSA", status="alla", ansvarig=eva))
    assert r_val.status_code == 200
    form = BeautifulSoup(r_val.text, "html.parser").select_one("#arenden form.eht-sok")
    assert form.find("input", attrs={"name": "q"})["value"] == "svart"
    assert form.find("select", attrs={"name": "typ"}).find("option", attrs={"value": "ELEVHALSA"}).has_attr("selected")
    assert form.find("select", attrs={"name": "status"}).find("option", attrs={"value": "alla"}).has_attr("selected")
    assert form.find("select", attrs={"name": "ansvarig"}).find("option", attrs={"value": str(eva)}).has_attr("selected")


def test_eht_synlighet_och_behorighet(env):
    """Icke-elevärenden läcker aldrig, Väntar på dig/otagna påverkas inte av sökning, ADMIN/SYSADMIN/REVISOR får 403 (T3)."""
    client, db = env
    byt(client, "ADMIN")
    avtal_id = client.post("/api/arenden", data={"rubrik": "Hemligt avtal", "typ": "AVTAL"}, headers=cid(client)).json()["id"]
    nr_avtal = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (avtal_id,))
    assert client.post("/api/arenden", data={"rubrik": "Ett otaget elevärende", "typ": "ELEVHALSA"}, headers=cid(client)).status_code == 200

    byt(client, "EHT")
    eva = id_for_roll(db, "EHT")
    aid = skapa(client, rubrik="Ett ärende med en uppgift")
    assert client.post(UPPGIFT_VAG.format(aid=aid), data={"text": "Ring föräldern", "ansvarig": str(eva),
                                                          "tidsmal_at": "2027-05-01"}, headers=cid(client)).status_code == 200

    assert nr_avtal not in arenden_i_kortet(client, sokad(client, status="alla", q="hemligt"))[0]
    assert nr_avtal not in arenden_i_kortet(client, sokad(client, status="alla"))[0]
    assert "Hemligt avtal" not in client.get("/eht?status=alla&q=hemligt").text

    sida = BeautifulSoup(client.get(sokad(client, q="ingenting")).text, "html.parser")
    assert "Ring föräldern" in sida.find(id="vantar").get_text()
    assert "Ett otaget elevärende" in sida.find(id="utan-del").get_text()

    for roll in ("ADMIN", "SYSADMIN", "REVISOR"):
        byt(client, roll)
        assert client.get("/eht").status_code == 403, roll
        assert client.get("/eht?q=hemligt").status_code == 403, roll
        assert client.get("/eht?status=alla").status_code == 403, roll


def test_eht_sok_sida_avslutade_filtext_filter_och_roller(env):
    """Tidigare test_eht_sok_sida.py: /eht/sok hittar öppna/avslutade, filtext, filter, %-escape och spärrar andra roller."""
    client, db = env
    logga_in(client, "EHT")
    oppet = skapa_elevarende(client)
    aid = skapa_elevarende(client)
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    _fil(client, aid, f"Kartläggning av läsförståelsen. Eleven ritade {ORD} bo på rasten.")
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Stödet är på plats."}, headers=cid(client)).status_code == 200

    s = _sok_sida(client)
    assert s.select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']")
    assert "Avslutat" in s.select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']").find_parent("tr").get_text()
    assert s.select_one("#klasser") and not s.select_one("#sok-handlingar-del")
    assert _sok_sida(client, q=nr).select_one(f"#sok-arenden a[href='/eht/arenden/{aid}']")
    sq = _sok_sida(client, q=ORD)
    rad = sq.select_one(f"#sok-handlingar a[href='/eht/arenden/{aid}#handlingar']").find_parent("tr")
    assert rad.select_one("mark") and ORD in rad.select_one("mark").get_text().lower()
    assert rad.select_one("a[href^='/eht/filer/']") and nr in rad.get_text()
    assert client.get(rad.select_one("a[href^='/eht/filer/']")["href"]).status_code == 200
    assert sq.select_one("#personer")
    meny = sq.find("nav", attrs={"aria-label": "Huvudmeny"})
    assert meny.select_one("a.active")["href"] == "/eht/sok" and meny.select_one("a.active").get_text() == "Sök"
    assert BeautifulSoup(client.get("/eht/personer").text, "html.parser").select_one("#sok-arenden")

    # Filter + % escape.
    sf = _sok_sida(client, status="oppen", typ="ELEVHALSA")
    assert sf.select_one("#sok-status option[value=oppen]").has_attr("selected")
    assert sf.select_one(f"#sok-arenden a[href='/eht/arenden/{oppet}']")
    assert not _sok_sida(client, status="avslutad").select_one(f"#sok-arenden a[href='/eht/arenden/{oppet}']")
    sp = _sok_sida(client, q="%")
    assert "Inga handlingar matchar" in sp.select_one("#sok-handlingar-del").get_text()
    assert "Ingen i registret" in sp.select_one("#personer").get_text()

    for roll in ("ADMIN", "REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        r = client.get("/eht/sok", params={"q": ORD}, follow_redirects=False)
        assert r.status_code in (303, 403, 404) and ORD not in r.text, roll


def test_eht_sok_sida_bara_elevarenden_och_inbjudna(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    hid = _fil(client, aid, f"Anteckning om {ORD} matsäck.")
    logga_in(client, "BESLUTSFATTARE")
    kid = client.post("/api/arenden", data={"typ": "KLAGOMAL", "rubrik": "Klagomål på skolmaten"}, headers=cid(client)).json()["id"]
    with sqlite3.connect(db) as c:
        c.execute("UPDATE handling SET arende_id = ? WHERE id = ?", (kid, hid))
    logga_in(client, "EHT")
    assert "Inga handlingar matchar" in _sok_sida(client, q=ORD).select_one("#sok-handlingar-del").get_text()
    assert not _sok_sida(client).select_one(f"#sok-arenden a[href='/eht/arenden/{kid}']")
    logga_in(client, "BESLUTSFATTARE")
    eva = id_for_roll(db, "EHT")
    assert client.post(f"/api/arenden/{kid}/eht-inbjudan", data={"anvandare_id": str(eva)}, headers=cid(client)).status_code == 200
    logga_in(client, "EHT")
    assert _sok_sida(client, q=ORD).select_one(f"#sok-handlingar a[href='/eht/arenden/{kid}#handlingar']")
    rad = _sok_sida(client, status="alla").select_one(f"#sok-arenden a[href='/eht/arenden/{kid}']").find_parent("tr")
    assert "Inbjuden" in rad.get_text() and "Klagomål" in rad.get_text()
    logga_in(client, "BESLUTSFATTARE")
    assert not _sok_sida(client, q=ORD).select_one(f"#sok-handlingar a[href='/eht/arenden/{kid}#handlingar']")
