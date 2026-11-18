"""Fel som hittades i genomgången 2026-11-15 (användaren: gå igenom alla nya flöden som varje roll, och rätta felen)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
from pathlib import Path

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def test_kvittot_byts_inte_mot_en_statusruta(env):
    """H3: app.js visade sidans gröna statusruta (till exempel "Du läste anmälan …") i stället för kvittot för det
    man just gjorde. Bara kvittorutan från ?klart= (data-kvitto) får ta kvittots plats."""
    client, _ = env
    js = (ROOT / "src" / "diarium" / "static" / "app.js").read_text()
    assert "querySelector('.notis.klar[data-kvitto]')" in js and "querySelector('.notis.klar')" not in js
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/?klart=granskad-alla").text, "html.parser")
    assert s.select_one(".notis.klar").has_attr("data-kvitto")


# --- Styrelsens sidor ----------------------------------------------------------------------------------------------
import sys  # noqa: E402
import os  # noqa: E402
from urllib.parse import unquote  # noqa: E402

import pytest  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, rader  # noqa: E402
from test_eht import byt  # noqa: E402
from test_huvudman_ansvar import SENAST, anmalt_arende, bedom, html  # noqa: E402
from test_huvudman_hb import _att_gora, _avsluta, _franvaroanmalan, _nr  # noqa: E402
from test_huvudman_ansvar import begar  # noqa: E402
import json  # noqa: E402
import sqlite3  # noqa: E402


def test_racker_inte_i_ett_avslutat_arende_oppnar_det_igen(env, klagomal_ai):
    """H5, H10: styrelsen bedömer Räcker inte efter att ärendet är avslutat. Förut fick rektorn bara en notis och kunde
    inte göra något i det avslutade ärendet, raden "skriv din bedömning" stod kvar och anmälan stod som Inte läst.
    Nu öppnas ärendet igen och rektorn får uppgiften att åtgärda och återrapportera, med datumet."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _avsluta(client, db, aid)
    byt(client, "HUVUDMAN")
    s = html(client, f"/huvudman/{rid}")
    assert s.select_one("#bedomning-senast") and "öppnas det igen" in s.select_one("#bedomning-oppnas").get_text()
    r = bedom(client, rid, bedomning="RACKER_INTE", text="Elev A behöver mer stöd.", senast=SENAST,
              beslutsform="SAMMANTRADE")
    assert r.status_code == 200, r.text[:300]
    assert "återrapportera senast" in unquote(r.headers.get("X-Klart", "")), "kvittot säger vad som händer nu (H6)"
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "OPPEN"
    assert rader(db, f"SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = {aid} AND mall = 'SVAR_HUVUDMAN' "
                     "AND klar_at IS NULL") == 1
    assert _att_gora(client, _nr(db, aid)) == "", "inget kvar för styrelsen förrän rektorn har svarat"
    assert rader(db, f"SELECT sedd_at IS NOT NULL FROM huvudman_anmalan WHERE id = {rid}") == 1
    assert not html(client, "/huvudman").find(id="huvudman-olasta"), "den som bedömer har läst anmälan"
    # Rektorn ser uppgiften i Väntar på dig.
    byt(client, "BESLUTSFATTARE")
    att = html(client, "/").find(id="att-gora").get_text(" ", strip=True)
    assert f"Uppgift i ärende {_nr(db, aid)}: Svara huvudman: åtgärda och återrapportera" in att, att


def test_racker_i_ett_avslutat_arende_oppnar_det_inte(env, klagomal_ai):
    client, db = env
    aid, rid = anmalt_arende(client, db)
    _avsluta(client, db, aid)
    byt(client, "HUVUDMAN")
    r = bedom(client, rid, bedomning="RACKER", text="", senast=SENAST, beslutsform="DELEGATION")
    assert r.status_code == 200, r.text[:300]
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    assert _att_gora(client, _nr(db, aid)) == ""


def test_registratorn_ser_styrelsens_sida_som_styrelsens(env, klagomal_ai):
    """H7, H8, H9: registratorn läser 'Styrelsens att göra' och 'som styrelsen inte har läst', aliasen är inte länkar
    som ger 403, och styrelsen ser att bedömningen är införd av registratorn (och inte 'Din bedömning')."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "ADMIN")
    s = html(client, "/huvudman")
    assert s.find(id="att-gora-rubrik").get_text(strip=True) == "Styrelsens att göra"
    assert "som styrelsen inte har läst" in s.find(id="huvudman-olasta").get_text()
    # Aliasen är text för registratorn: sidan Personer har bara styrelsen (plan 2026-11-12, H9). Förut en länk som gav 403.
    assert not s.select('a[href^="/huvudman/personer/"]')
    assert client.get("/huvudman/personer").status_code == 403
    r = bedom(client, rid, bedomning="RACKER", text="", beslutsform="SAMMANTRADE", protokoll="2026-11-20 § 4")
    assert r.status_code == 200, r.text[:300]
    byt(client, "HUVUDMAN")
    s = html(client, "/huvudman")
    assert s.find(id="att-gora-rubrik").get_text(strip=True) == "Att göra"
    steg = html(client, f"/huvudman/{rid}").find(id="uppfoljning-steg").get_text(" ", strip=True)
    assert "Införd av registratorn." in steg and "Styrelsens bedömning" in steg and "Din bedömning" not in steg, steg


def test_styrelsens_tabeller_staplas_pa_mobil(env, klagomal_ai):
    """H12: på en mobil lade styrelsens tabeller texten ovanpå varandra (Idags kortlayout med ikonkolumn). Tabellerna är
    staplade: varje cell har sin rubrik."""
    client, db = env
    anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    for vag, sel in (("/huvudman", "#huvudman-lista"), ("/elevarenden", "#ovriga-lista")):
        t = html(client, vag).select_one(sel)
        assert t and "staplad" in t["class"], vag
        celler = t.select("tbody td")
        assert celler and all(td.has_attr("data-etikett") or "s-namn" in (td.get("class") or []) for td in celler), vag



# --- Barnen i genomgången: elevärenden (C), begäran och beslut (B) ----------------------------------------------
def _personal_utovare(client, db, aid):
    pid = rader(db, "SELECT MIN(id) FROM person WHERE typ = 'PERSONAL' AND aktiv = 1")
    r = client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": pid, "del_roll": "UTOVARE"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:300]


def test_krankning_av_personal_behaller_anmalan_till_huvudmannen(env):
    """C1: ärendet registrerades som kränkning av någon i personalen, och en i personalen står som den som utsatte
    eleven. AI-stödets utkast i Dokumentera sa "Eleven upplever sig kränkt", och efter Spara försvann steget Anmäl till
    huvudmannen. Lagen kräver anmälan (skollagen 6 kap. 10 §)."""
    from test_eht_formular import INFORMERA, sida, skicka, uppgift
    client, db = env
    byt(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkning, åk 7",
                                         "allvar": "Kränkning av någon i personalen"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    _personal_utovare(client, db, aid)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    # Formuläret visar valet från registreringen, också när AI-stödet har gissat något annat.
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?",
                  (json.dumps({"utkast": {"allvar": "Eleven upplever sig kränkt"}, "utkast_av": "AI"}), uid))
    c.close()
    vald = sida(client, aid, uid).select_one("select[name=allvar] option[selected]")
    assert vald and vald.get_text(strip=True) == "Kränkning av någon i personalen", vald
    # Även om den som dokumenterar väljer "Eleven upplever sig kränkt" står steget kvar: personal utsatte eleven.
    assert skicka(client, aid, uid, {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = {aid} AND mall = 'ANMAL_HUVUDMAN'") == 1


def test_svara_huvudmannen_far_ingen_python_lista(env, klagomal_ai):
    """C5: åtgärderna (en lista med rader) fylldes i som Python-text i fältet Åtgärder i Svara huvudmannen."""
    from test_eht_formular import sida
    client, db = env
    aid, rid = anmalt_arende(client, db)
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO arende_uppgift (arende_id, text, mall, data, klar_at) VALUES (?, 'Bestäm åtgärder', "
                  "'ATGARDER', ?, '2026-10-21T08:00:00')", (aid, json.dumps({"varden": {"atgarder": [
                      {"atgard": "Egen åtgärd", "egen": "Samtal med eleven", "vem": "Mentorn"}]}})))
    c.close()
    byt(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    byt(client, "BESLUTSFATTARE")
    uid = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid} AND mall = 'SVAR_HUVUDMAN'")
    s = sida(client, aid, uid)
    assert "{'" not in s.get_text() and "[{" not in str(s.select("textarea")), s.select("textarea")


def test_en_begaran_at_gangen(env, klagomal_ai):
    """C3: två öppna begäranden gav två likadana uppgifter hos rektorn. Den andra får 409."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "HUVUDMAN")
    assert begar(client, rid).status_code == 200
    r = begar(client, rid, text="En fråga till.")
    assert r.status_code == 409 and "förra begäran" in r.json()["detail"], r.text
    byt(client, "ADMIN")
    assert begar(client, rid, text="En fråga till.").status_code == 409


def test_avslutstexten_behaller_namnen_sa_att_tvatten_hittar_dem():
    """C4: förslaget till avslutstexten gjorde om allt till små bokstäver. Då missade tvätten "vera", och styrelsen såg
    elevens förnamn i det anonymiserade ärendet. H4: "Lena Rask" (mamman, samma efternamn som eleven) blev
    "[namn] Elev 3"."""
    from diarium.eht_anonym import tvatta
    from diarium.eht_mallar import sammanfattning
    t = sammanfattning([{"mall": "ATGARDER", "data": json.dumps({"varden": {"atgarder": [
        {"atgard": "Egen åtgärd", "egen": "Samtal med Vera och hennes mamma"}]}})}])
    assert "Vera" in t
    karta = {"Vera Vaskadotter": "Elev 2", "Vera": "Elev 2", "Vaskadotter": "Elev 2", "Rask": "Elev 3", "Lena": "[namn]"}
    assert "Vera" not in tvatta(t, karta) and "Elev 2" in tvatta(t, karta)
    assert tvatta("Vi följer upp med mamma Lena Rask.", karta) == "Vi följer upp med mamma [namn]."
    assert tvatta("Elev 3 och Rask.", karta) == "Elev 3 och Elev 3."


def test_styrelsens_sida_sager_vem_som_forde_in_och_ratt_lagrum(env, klagomal_ai):
    """C2: styrelsen såg "Din begäran" för en begäran som registratorn förde in. C7: frånvaro har inte 6 kap. 10 a §."""
    client, db = env
    aid, rid = anmalt_arende(client, db)
    byt(client, "ADMIN")
    assert begar(client, rid).status_code == 200
    byt(client, "HUVUDMAN")
    s = html(client, f"/huvudman/{rid}")
    steg = s.find(id="uppfoljning-steg").get_text(" ", strip=True)
    assert "Styrelsens begäran" in steg and "införd av registratorn" in steg and "Din begäran" not in steg, steg
    assert "6 kap. 10 a §" in s.find(id="uppfoljning").get_text()
    faid, frid = _franvaroanmalan(client, db)
    byt(client, "HUVUDMAN")
    t = html(client, f"/huvudman/{frid}").find(id="uppfoljning").get_text(" ", strip=True)
    assert "7 kap. 19 a §" in t and "6 kap. 10 a §" not in t, t


def test_fel_roll_far_en_hel_mening():
    """C11: "Det här gör registratorn och systemadministratören och huvudmannen"."""
    from diarium.api import behorighet_text
    t = behorighet_text({"roll": "BESLUTSFATTARE"}, ("ADMIN", "HUVUDMAN"))
    assert t.startswith("Det här gör registratorn, systemadministratören och huvudman."), t
    t = behorighet_text({"roll": "BESLUTSFATTARE"}, ("HUVUDMAN", "ADMIN", "SYSADMIN"))
    assert t.startswith("Det här gör huvudman, registratorn och systemadministratören."), t



def test_diarieutdraget_i_beslutet(env):
    """B2, B3, B4, B6, B7: diarieutdraget med dolda uppgifter. Ingen varning "Inget är maskat" (det dolda står inte i
    filen), inget "AI-utkast" och ingen AI-kontroll före beslutet, huvudlagrummet är det första skälets, formuläret
    räknar upp alla lagrum i beslutet, och ett tidigare utdrag skickas inte till AI-stödets prövning."""
    from bs4 import BeautifulSoup
    from test_namn_lag import JOURNALIST, _elevhalsa, _post, _utdraget
    from test_ui_flows import logga_in
    client, db = env
    _elevhalsa(db)
    logga_in(client, "BESLUTSFATTARE")
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag").status_code == 200
    forsta = _utdraget(db, JOURNALIST)["handling_id"]
    r = _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT sekretess_ai_begard_at FROM handling WHERE id = {forsta}") is None, "B4"
    u = _utdraget(db, JOURNALIST)
    assert u["lagrum"] == "OSL 23:2", u["lagrum"]  # elevhälsan först, som i motiveringen (B3)
    s = BeautifulSoup(client.get(f"/beslut/{JOURNALIST}").text, "html.parser")
    h = s.find(id=f"h{JOURNALIST}-{u['handling_id']}")
    assert not h.select_one(".inget-maskat") and "Inget maskat än" not in h.get_text()
    assert "Diariets prövning" in h.get_text() and "AI-utkast" not in h.get_text()
    assert "AI-stödet har inte granskat" not in h.get_text()
    form = s.find(attrs={"hx-post": f"/api/begaran/{JOURNALIST}/beslut"})
    assert "Diarieutdrag" not in form["hx-confirm"] and "Kontrollera först" not in form.get_text(), form["hx-confirm"]
    lag = form.get_text(" ", strip=True)
    assert all(x in lag for x in ("OSL 21:7", "OSL 23:2 st.2")), lag


def test_utlamnande_till_vardnadshavaren_har_ratt_skal(env):
    """B10: uppgifter med sekretess lämnades ut till vårdnadshavaren, men beslutet sa "inte funnit något hinder"."""
    from test_namn_lag import ELEV, KARIN, NEUTRAL, _besluta, _beslutstext, _provning
    from test_ui_flows import logga_in
    client, db = env
    _provning(db, KARIN, NEUTRAL)
    logga_in(client, "BESLUTSFATTARE")
    overv = "Den som begär är mamma till eleven. Sekretessen gäller i regel inte mot vårdnadshavaren (12 kap. 3 § OSL)."
    r = _besluta(client, KARIN, typ="UTLAMNANDE", onskad_form="HAMTAS", sekretess_utlamnas="1", motivering=overv)
    assert r.status_code == 200, r.text
    besl = " ".join(_beslutstext(db, KARIN).split())
    assert "inte funnit något hinder" not in besl, besl
    assert "12 kap. 3 § OSL" in besl and "fortfarande sekretess mot andra" in besl and overv in besl, besl
    assert ELEV not in besl or "Begärda handlingar" in besl


def test_oppna_formularet_sager_legitimation_och_sokningen_sager_inte_tomt(env):
    """B1, B15, B16."""
    client, db = env
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
    c.close()
    t = " ".join(client.get("/oppet/begar").text.split())
    assert "bara ut mot legitimation" in t and "Lämnar skolan inte ut allt, får du ett skriftligt beslut" in t
    t = client.get("/oppet?q=xyzzyfinnsinte").text
    assert "Inga handlingar i det öppna diariet än." not in t
