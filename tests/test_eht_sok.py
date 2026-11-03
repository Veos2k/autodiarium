"""Sökning bland elevärendena i EHT-portalen (uppdrag A1, 2026-10-21).

Sökningen är en del av /eht: fritext i ärendenummer, rubrik eller deltagarnamn, plus filter för typ, status,
år och ansvarig. Allt prövas som en människa gör det: HTTP-anrop och det som syns i kortet "Elevärenden"
(AGENTS.md T1 och T4). Den negativa rollen prövas också (T3).
"""
import os
import sqlite3
import sys
from urllib.parse import urlencode

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import (DELTAGARE_VAG, ELEV, UPPGIFT_VAG, cid, env, id_for_roll,  # noqa: E402,F401
                                logga_in, rader)

RESULTAT = {"anteckning": "Utrett med samtal, åtgärder gjorda och uppföljda."}


def byt(client, roll):
    client.cookies.clear()
    return logga_in(client, roll)


def skapa(client, typ="ELEVHALSA", rubrik="Ett elevärende"):
    """Ett elevärende via den riktiga vägen (EHT som skapar det blir ansvarig)."""
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": typ}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def stang(client, db, aid):
    """Avslutar ärendet med ett skrivet resultat (R5: det är inget beslut). Uppgifterna görs klara först,
    via HTTP (inga SQL-INSERT, AGENTS.md T1)."""
    eva = id_for_roll(db, "EHT")
    for (uid,) in sqlite3.connect(db).execute(
            "SELECT id FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ?", (aid, eva)):
        r = client.post(f"/api/arenden/{aid}/uppgift/{uid}/klar", headers=cid(client))
        assert r.status_code == 200, r.text[:200]
    r = client.post(f"/api/arenden/{aid}/avsluta", data=RESULTAT, headers=cid(client))
    assert r.status_code == 200, r.text[:200]


def arenden_i_kortet(client, url="/eht"):
    """Ärendenumren i tabellen i kortet "Elevärenden" (T4: det användaren ser, inte hela sidan)."""
    r = client.get(url)
    assert r.status_code == 200, r.text[:200]
    kort = BeautifulSoup(r.text, "html.parser").find(id="arenden")
    assert kort is not None, "Sidan saknar kortet 'Elevärenden'"
    tabell = kort.find("table", id="eht-arenden")
    if tabell is None:
        return [], kort
    return [tr.find_all("td")[0].get_text(strip=True) for tr in tabell.find("tbody").find_all("tr")], kort


def sokad(client, **parametrar):
    """Söker i portalen på vanligt sätt: /eht med frågeparametrar."""
    return "/eht?" + urlencode(parametrar)


# ---------------------------------------------------------------- avslutade ärenden


def test_avslutat_arende_hittas_med_status_alla_och_avslutad(env):
    client, db = env
    logga_in(client, "EHT")
    stangt = skapa(client, rubrik="Ett avslutat ärende")
    stang(client, db, stangt)
    oppet = skapa(client, rubrik="Ett öppet ärende")
    nr_stangt = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (stangt,))
    nr_oppet = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (oppet,))

    nrs, _ = arenden_i_kortet(client)                      # standard: bara de öppna
    assert nr_stangt not in nrs, "Ett avslutat ärende får inte stå bland de öppna"
    assert nr_oppet in nrs, "Det öppna ärendet ska stå med i standardlistan"
    nrs, _ = arenden_i_kortet(client, sokad(client, status="alla"))
    assert nr_stangt in nrs, "Med status=alla ska det avslutade ärendet synas"
    assert nr_oppet in nrs, "Med status=alla ska det öppna ärendet synas"
    nrs, _ = arenden_i_kortet(client, sokad(client, status="avslutad"))
    assert nr_stangt in nrs, "Med status=avslutad ska det avslutade ärendet synas"
    assert nr_oppet not in nrs, "Med status=avslutad ska det öppna ärendet inte synas"


def test_visa_alla_visar_fortfarande_avslutade(env):
    """Den gamla länken ?visa=alla betyder fortfarande alla (uppdraget: statusfältet ersätter den)."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa(client, rubrik="Ett avslutat ärende")
    stang(client, db, aid)
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))

    nrs, kort = arenden_i_kortet(client, "/eht?visa=alla")
    assert nr in nrs, "?visa=alla ska visa de avslutade ärendena"
    val = kort.find("select", attrs={"name": "status"})
    assert val.find("option", attrs={"value": "alla"}).has_attr("selected"), "Statusfältet ska stå på alla"


# ---------------------------------------------------------------- fritext


def test_sok_hittar_pa_rubrik_arendenummer_och_elevnamn(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa(client, rubrik="Svart på nätet i klassen")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    r = client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": ELEV}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]

    nrs, _ = arenden_i_kortet(client, sokad(client, q="svart på nätet"))
    assert nr in nrs, "Sökning på rubriken ska hitta ärendet"
    nrs, _ = arenden_i_kortet(client, sokad(client, q=nr))
    assert nr in nrs, "Sökning på ärendenumret ska hitta ärendet"
    nrs, _ = arenden_i_kortet(client, sokad(client, q="vera"))
    assert nr in nrs, "Sökning på deltagarens namn ska hitta ärendet"
    nrs, _ = arenden_i_kortet(client, sokad(client, q=ELEV.upper()))
    assert nr in nrs, "Sökningen ska vara skiftlägesokänslig"
    nrs, _ = arenden_i_kortet(client, sokad(client, q="något annat"))
    assert nr not in nrs, "En fritext som inte matchar ska inte hitta ärendet"


def test_sokningen_hittar_aa_ae_och_o_ocksa_i_stor_liten_variante(env):
    """SQLite:s egen lower() klarar bara ASCII. Sökningen ska ändå hitta ett ä på stor bokstav."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa(client, rubrik="NÄTVERKSPROBLEM i klassen")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    nrs, _ = arenden_i_kortet(client, sokad(client, q="nätverksproblem"))
    assert nr in nrs, "Sökningen ska hitta å, ä och ö oavsett storlek"


def test_jokertecken_escapas_i_sokningen(env):
    """% och _ i den sökte texten är vanliga tecken, inte jokertecken."""
    client, db = env
    logga_in(client, "EHT")
    skapa(client, rubrik="Ett vanligt ärende")
    skapa(client, rubrik="Ett annat ärende")
    alla, _ = arenden_i_kortet(client, sokad(client, status="alla"))
    assert len(alla) >= 2, "Testet behöver flera ärenden"
    for tecken in ("%", "_"):
        nrs, _ = arenden_i_kortet(client, sokad(client, status="alla", q=tecken))
        assert nrs != alla, f"q={tecken} ska inte ge alla ärenden"
        assert nrs == [], f"q={tecken} ska inte matcha något (escapen fungerar inte)"


def test_script_escapas_i_sokrutan(env):
    client, db = env
    logga_in(client, "EHT")
    r = client.get(sokad(client, q="<script>alert(1)</script>"))
    assert r.status_code == 200, r.text[:200]
    assert "<script>alert(1)</script>" not in r.text, "Söktexten ska inte skrivas ut som kod"
    assert "&lt;script&gt;" in r.text, "Söktexten ska visas escapat i sökrutan"


# ---------------------------------------------------------------- filter


def test_typ_ar_och_ansvarig_filtrerar(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa(client, typ="ELEVHALSA", rubrik="Ett filterat ärende")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    ar = rader(db, "SELECT substr(oppnad_at, 1, 4) FROM arende WHERE id = ?", (aid,))
    eva = id_for_roll(db, "EHT")

    nrs, _ = arenden_i_kortet(client, sokad(client, typ="ELEVHALSA"))
    assert nr in nrs, "Rätt typ ska hitta ärendet"
    nrs, _ = arenden_i_kortet(client, sokad(client, typ="FRANVARO"))  # Ändrat medvetet (användaren 2026-11-03): klagomål och olycka är diariets ärenden, inte elevhälsans.
    assert nr not in nrs, "En annan typ ska inte hitta ärendet"

    nrs, _ = arenden_i_kortet(client, sokad(client, ar=ar))
    assert nr in nrs, "Rätt år ska hitta ärendet"
    nrs, _ = arenden_i_kortet(client, sokad(client, ar="1999"))
    assert nr not in nrs, "Ett annat år ska inte hitta ärendet"

    nrs, _ = arenden_i_kortet(client, sokad(client, ansvarig=eva))
    assert nr in nrs, "Rätt ansvarig ska hitta ärendet"
    nrs, _ = arenden_i_kortet(client, sokad(client, ansvarig=id_for_roll(db, "REVISOR")))
    assert nr not in nrs, "En annan ansvarig ska inte hitta ärendet"


def test_ogiltiga_filter_varderas_och_ignoreras(env):
    """Ett värde som inte stämmer ignoreras: sökningen faller tillbaka på de öppna ärendena."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa(client, rubrik="Ett öppet ärende")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    for url in ("/eht?typ=ARENDE", "/eht?ar=20xx", "/eht?ansvarig=abc", "/eht?status=vael", "/eht?q="):
        nrs, _ = arenden_i_kortet(client, url)
        assert nr in nrs, f"{url} ska ignoreras och visa de öppna ärendena"


def test_valda_varden_star_kvar_efter_sokningen(env):
    client, db = env
    logga_in(client, "EHT")
    skapa(client, typ="ELEVHALSA", rubrik="Ett ärende")
    eva = id_for_roll(db, "EHT")
    r = client.get(sokad(client, q="ett", typ="ELEVHALSA", status="alla", ansvarig=eva))
    assert r.status_code == 200, r.text[:200]
    # Sökformuläret (Nytt elevärende står också i sektionen sedan 2026-10-23 och har en egen lista "typ").
    kort = BeautifulSoup(r.text, "html.parser").select_one("#arenden form.eht-sok")
    assert kort.find("input", attrs={"name": "q"})["value"] == "ett"
    assert kort.find("select", attrs={"name": "typ"}).find("option", attrs={"value": "ELEVHALSA"}).has_attr("selected")
    assert kort.find("select", attrs={"name": "status"}).find("option", attrs={"value": "alla"}).has_attr("selected")
    assert kort.find("select", attrs={"name": "ansvarig"}).find("option", attrs={"value": str(eva)}).has_attr("selected")


def test_sokresultat_visar_traffar_och_rensa_sokningen(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa(client, rubrik="Ett sökbart ärende")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    nrs, kort = arenden_i_kortet(client, sokad(client, q="sökbart"))
    assert nr in nrs
    rubrik = kort.find(id="arenden-rubrik").get_text(strip=True)
    assert rubrik == "Sökresultat", rubrik
    assert f"{len(nrs)} träff" in kort.get_text(), "Antalet träffar ska stå under rubriken"
    rensa = kort.find("a", href="/eht")
    assert rensa and rensa.get_text(strip=True) == "Rensa sökningen"
    # Utan sökning är rubriken "Öppna elevärenden" och det finns ingen träffrad.
    nrs, kort = arenden_i_kortet(client)
    assert kort.find(id="arenden-rubrik").get_text(strip=True) == "Öppna elevärenden"
    assert "träff" not in kort.get_text()
    assert not kort.find("a", string="Rensa sökningen")


def test_inga_traffar_sager_det(env):
    client, db = env
    logga_in(client, "EHT")
    nrs, kort = arenden_i_kortet(client, sokad(client, q="ingenstans"))
    assert nrs == []
    assert "Inga elevärenden matchar sökningen." in kort.get_text()


# ---------------------------------------------------------------- synlighet


def test_icke_elevarende_syns_aldrig_even_med_matchande_rubrik(env):
    """Ett ärende av en annan typ får inte synas i portalen, inte ens när rubriken matchar sökningen."""
    client, db = env
    byt(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Hemligt avtal", "typ": "AVTAL"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))

    byt(client, "EHT")
    nrs, _ = arenden_i_kortet(client, sokad(client, status="alla", q="hemligt"))
    assert nr not in nrs, "Ett ärende som inte är ett elevärende får inte synas"
    nrs, _ = arenden_i_kortet(client, sokad(client, status="alla"))
    assert nr not in nrs
    assert "Hemligt avtal" not in client.get("/eht?status=alla&q=hemligt").text, "Rubriken får inte läcka"


def test_sokningen_paverar_inte_vantan_pa_dig_och_de_otaggade(env):
    """Listorna "Väntar på dig" och "Ingen har tagit de här ärendena" påverkas inte av sökningen."""
    client, db = env
    logga_in(client, "EHT")
    eva = id_for_roll(db, "EHT")
    aid = skapa(client, rubrik="Ett ärende med en uppgift")
    r = client.post(UPPGIFT_VAG.format(aid=aid), data={"text": "Ring föräldern", "ansvarig": str(eva),
                                                      "tidsmal_at": "2027-05-01"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    # Ett ärende som ingen har tagit (registratorn har skapat det).
    byt(client, "ADMIN")
    r = client.post("/api/arenden", data={"rubrik": "Ett otaget elevärende", "typ": "ELEVHALSA"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]

    byt(client, "EHT")
    sida = BeautifulSoup(client.get(sokad(client, q="ingenting")).text, "html.parser")
    vantar = sida.find(id="vantar").get_text()
    assert "Ring föräldern" in vantar, "Sökningen ska inte tömma listan 'Väntar på dig'"
    # Ändrat medvetet (användaren 2026-11-02): listorna är egna hopfällbara delar; de otagna står i #utan-del, och "Jag tar ärendet" stannar på /eht (?stanna=1).
    assert "Ett otaget elevärende" in sida.find(id="utan-del").get_text(), \
        "Sökningen ska inte tömma listan 'Ingen har tagit de här ärendena'"


def test_admin_och_revisor_far_inte_eht(env):
    """T3: rollerna som inte får se portalen får inte se den nu heller."""
    client, db = env
    for roll in ("ADMIN", "SYSADMIN", "REVISOR"):
        byt(client, roll)
        assert client.get("/eht").status_code == 403, roll
        assert client.get("/eht?q=hemligt").status_code == 403, roll
        assert client.get("/eht?status=alla").status_code == 403, roll


def test_soktexten_hamnar_aldrig_i_sql_strangen(env):
    """Ett citattecken eller en fråga i söktexten ska inte kunna göra något med frågan."""
    client, db = env
    logga_in(client, "EHT")
    skapa(client, rubrik="Ett ärende")
    for text in ("'", '"', "1 OR 1=1", "'; DROP TABLE arende; --"):
        nrs, _ = arenden_i_kortet(client, sokad(client, q=text))
        assert nrs == [], f"q={text!r} ska inte hitta något"
    assert rader(db, "SELECT COUNT(*) FROM arende") >= 1, "Tabellen ska finnas kvar"
