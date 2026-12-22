"""Fel som hittades i genomgången 2026-11-15 (användaren: gå igenom alla nya flöden som varje roll, och rätta felen)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import json
import os
import sqlite3
import sys
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402
from test_elevarende_p0 import cid, rader  # noqa: E402
from test_huvudman_ansvar import SENAST, anmalt_arende, bedom, begar, html  # noqa: E402
from test_huvudman_hb import _att_gora, _avsluta, _franvaroanmalan, _nr  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[1]


def _personal_utovare(client, db, aid):
    pid = rader(db, "SELECT MIN(id) FROM person WHERE typ = 'PERSONAL' AND aktiv = 1")
    r = client.post(f"/api/eht/arenden/{aid}/deltagare-person", data={"person_id": pid, "del_roll": "UTOVARE"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:300]


def test_enhetskontroller_avslut_tvatt_och_behorighet():
    """C4/H4 (avslutstext behåller namn så tvätten hittar dem) och C11 (fel roll får hel mening)."""
    from diarium.api import behorighet_text
    from diarium.eht_anonym import tvatta
    from diarium.eht_mallar import sammanfattning

    t = sammanfattning([{"mall": "ATGARDER", "data": json.dumps({"varden": {"atgarder": [
        {"atgard": "Egen åtgärd", "egen": "Samtal med Vera och hennes mamma"}]}})}])
    assert "Vera" in t
    karta = {"Vera Vaskadotter": "Elev 2", "Vera": "Elev 2", "Vaskadotter": "Elev 2", "Rask": "Elev 3", "Lena": "[namn]"}
    assert "Vera" not in tvatta(t, karta) and "Elev 2" in tvatta(t, karta)
    assert tvatta("Vi följer upp med mamma Lena Rask.", karta) == "Vi följer upp med förälder [namn]."  # utan kön (AH6, 2026-12-22)
    assert tvatta("Elev 3 och Rask.", karta) == "Elev 3 och Elev 3."

    t1 = behorighet_text({"roll": "BESLUTSFATTARE"}, ("ADMIN", "HUVUDMAN"))
    assert t1.startswith("Det här gör registratorn, systemadministratören och huvudman."), t1
    t2 = behorighet_text({"roll": "BESLUTSFATTARE"}, ("HUVUDMAN", "ADMIN", "SYSADMIN"))
    assert t2.startswith("Det här gör huvudman, registratorn och systemadministratören."), t2


def test_kvitto_oppet_portal_och_krankning_av_personal(env):
    """H3 (data-kvitto), B1/B15/B16 (öppna formuläret/sökningen) och C1 (kränkning av personal behåller anmälningssteg)."""
    from test_eht_formular import INFORMERA, sida, skicka, uppgift
    client, db = env

    # H3: kvittot byts inte mot statusruta.
    js = (ROOT / "src" / "diarium" / "static" / "app.js").read_text()
    assert "querySelector('.notis.klar[data-kvitto]')" in js and "querySelector('.notis.klar')" not in js
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/?klart=granskad-alla").text, "html.parser")
    assert s.select_one(".notis.klar").has_attr("data-kvitto")

    # B1, B15, B16: öppna formuläret och sökningen.
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
    c.close()
    t = " ".join(client.get("/oppet/begar").text.split())
    assert "bara ut mot legitimation" in t and "Lämnar skolan inte ut allt, får du ett skriftligt beslut" in t
    assert "Inga handlingar i det öppna diariet än." not in client.get("/oppet?q=xyzzyfinnsinte").text

    # C1: kränkning av personal behåller Anmäl till huvudmannen även efter AI-utkast/ändring.
    byt(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkning, åk 7",
                                          "allvar": "Kränkning av någon i personalen"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    _personal_utovare(client, db, aid)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?",
                  (json.dumps({"utkast": {"allvar": "Eleven upplever sig kränkt"}, "utkast_av": "AI"}), uid))
    c.close()
    vald = sida(client, aid, uid).select_one("select[name=allvar] option[selected]")
    assert vald and vald.get_text(strip=True) == "Kränkning av någon i personalen", vald
    assert skicka(client, aid, uid, {**INFORMERA, "allvar": "Eleven upplever sig kränkt"}).status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = {aid} AND mall = 'ANMAL_HUVUDMAN'") == 1


def test_huvudman_avslut_bedomning_och_mobiltabeller(env, klagomal_ai):
    """H5/H6/H10 (Räcker inte öppnar avslutat ärende igen; Räcker gör det inte) och H12 (staplade tabeller på mobil)."""
    client, db = env
    aid1, rid1 = anmalt_arende(client, db)
    _avsluta(client, db, aid1)
    byt(client, "HUVUDMAN")
    s = html(client, f"/huvudman/{rid1}")
    assert s.select_one("#bedomning-senast") and "öppnas det igen" in s.select_one("#bedomning-oppnas").get_text()
    r = bedom(client, rid1, bedomning="RACKER_INTE", text="Elev A behöver mer stöd.", senast=SENAST,
              beslutsform="SAMMANTRADE")
    assert r.status_code == 200, r.text[:300]
    assert "återrapportera senast" in unquote(r.headers.get("X-Klart", "")), "kvittot säger vad som händer nu (H6)"
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid1}") == "OPPEN"
    assert rader(db, f"SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = {aid1} AND mall = 'SVAR_HUVUDMAN' "
                     "AND klar_at IS NULL") == 1
    assert _att_gora(client, _nr(db, aid1)) == "", "inget kvar för styrelsen förrän rektorn har svarat"
    assert rader(db, f"SELECT sedd_at IS NOT NULL FROM huvudman_anmalan WHERE id = {rid1}") == 1
    assert not html(client, "/huvudman").find(id="huvudman-olasta"), "den som bedömer har läst anmälan"

    # H12: styrelsens tabeller staplas på mobil.
    for vag, sel in (("/huvudman", "#huvudman-lista"), ("/elevarenden", "#ovriga-lista")):
        t = html(client, vag).select_one(sel)
        assert t and "staplad" in t["class"], vag
        celler = t.select("tbody td")
        assert celler and all(td.has_attr("data-etikett") or "s-namn" in (td.get("class") or []) for td in celler), vag

    # Rektorn ser uppgiften i Väntar på dig.
    byt(client, "BESLUTSFATTARE")
    # Ett kort per ärende i stället för en rad (NS9, beslut av användaren 2026-12-22).
    att = html(client, "/").select_one(f"#att-gora #kort-{aid1}").get_text(" ", strip=True)
    assert _nr(db, aid1) in att and "Svara huvudman" in att and "åtgärda och återrapportera" in att.lower(), att

    # Räcker i ett avslutat ärende öppnar det inte.
    aid2, rid2 = anmalt_arende(client, db)
    _avsluta(client, db, aid2)
    byt(client, "HUVUDMAN")
    r2 = bedom(client, rid2, bedomning="RACKER", text="", senast=SENAST, beslutsform="DELEGATION")
    assert r2.status_code == 200, r2.text[:300]
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid2}") == "AVSLUTAD"
    assert _att_gora(client, _nr(db, aid2)) == ""


def test_huvudman_registrator_begaran_svar_och_lagrum(env, klagomal_ai):
    """H7–H9 (registratorns vy + införd bedömning), C2/C3/C5/C7 (en begäran åt gången, ingen Python-lista, rätt lagrum)."""
    from test_eht_formular import sida
    client, db = env

    # H7, H8, H9: registratorn ser styrelsens sida som styrelsens och för in bedömning.
    aid1, rid1 = anmalt_arende(client, db)
    byt(client, "ADMIN")
    s = html(client, "/huvudman")
    assert s.find(id="att-gora-rubrik").get_text(strip=True) == "Styrelsens att göra"
    assert "som styrelsen inte har läst" in s.find(id="huvudman-olasta").get_text()
    assert not s.select('a[href^="/huvudman/personer/"]')
    assert client.get("/huvudman/personer").status_code == 403
    assert bedom(client, rid1, bedomning="RACKER", text="", beslutsform="SAMMANTRADE",
                 protokoll="2026-11-20 § 4").status_code == 200
    byt(client, "HUVUDMAN")
    assert html(client, "/huvudman").find(id="att-gora-rubrik").get_text(strip=True) == "Att göra"
    steg = html(client, f"/huvudman/{rid1}").find(id="uppfoljning-steg").get_text(" ", strip=True)
    assert "Införd av registratorn." in steg and "Styrelsens bedömning" in steg and "Din bedömning" not in steg, steg

    # C2, C3, C5: registratorn för in begäran, andra begäran ger 409, och Svara huvudmannen får ingen Python-lista.
    aid2, rid2 = anmalt_arende(client, db)
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT INTO arende_uppgift (arende_id, text, mall, data, klar_at) VALUES (?, 'Bestäm åtgärder', "
                  "'ATGARDER', ?, '2026-10-21T08:00:00')", (aid2, json.dumps({"varden": {"atgarder": [
                      {"atgard": "Egen åtgärd", "egen": "Samtal med eleven", "vem": "Mentorn"}]}})))
    c.close()
    byt(client, "ADMIN")
    assert begar(client, rid2).status_code == 200
    assert begar(client, rid2, text="En fråga till.").status_code == 409
    byt(client, "HUVUDMAN")
    s2 = html(client, f"/huvudman/{rid2}")
    steg2 = s2.find(id="uppfoljning-steg").get_text(" ", strip=True)
    assert "Styrelsens begäran" in steg2 and "införd av registratorn" in steg2 and "Din begäran" not in steg2, steg2
    assert "6 kap. 10 a §" in s2.find(id="uppfoljning").get_text()
    r_dup = begar(client, rid2, text="En fråga till.")
    assert r_dup.status_code == 409 and "förra begäran" in r_dup.json()["detail"], r_dup.text
    byt(client, "BESLUTSFATTARE")
    uid = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid2} AND mall = 'SVAR_HUVUDMAN'")
    s_svar = sida(client, aid2, uid)
    assert "{'" not in s_svar.get_text() and "[{" not in str(s_svar.select("textarea")), s_svar.select("textarea")

    # C7: frånvaro har 7 kap. 19 a §, inte 6 kap. 10 a §.
    _faid, frid = _franvaroanmalan(client, db)
    byt(client, "HUVUDMAN")
    t = html(client, f"/huvudman/{frid}").find(id="uppfoljning").get_text(" ", strip=True)
    assert "7 kap. 19 a §" in t and "6 kap. 10 a §" not in t, t


def test_beslut_diarieutdrag_och_vardnadshavare(env):
    """B2–B4, B6–B7 (diarieutdrag i beslutet) och B10 (utlämnande till vårdnadshavare med sekretess)."""
    from test_namn_lag import ELEV, JOURNALIST, KARIN, NEUTRAL, _besluta, _beslutstext, _elevhalsa, _post, _provning, _utdraget
    client, db = env
    _elevhalsa(db)
    _provning(db, KARIN, NEUTRAL)
    logga_in(client, "BESLUTSFATTARE")

    # Diarieutdraget i JOURNALIST-beslutet.
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag").status_code == 200
    forsta = _utdraget(db, JOURNALIST)["handling_id"]
    r = _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT sekretess_ai_begard_at FROM handling WHERE id = {forsta}") is None, "B4"
    u = _utdraget(db, JOURNALIST)
    assert u["lagrum"] == "OSL 23:2", u["lagrum"]
    s = BeautifulSoup(client.get(f"/beslut/{JOURNALIST}").text, "html.parser")
    h = s.find(id=f"h{JOURNALIST}-{u['handling_id']}")
    assert not h.select_one(".inget-maskat") and "Inget maskat än" not in h.get_text()
    assert "Diariets prövning" in h.get_text() and "AI-utkast" not in h.get_text()
    assert "AI-stödet har inte granskat" not in h.get_text()
    form = s.find(attrs={"hx-post": f"/api/begaran/{JOURNALIST}/beslut"})
    assert "Diarieutdrag" not in form["hx-confirm"] and "Kontrollera först" not in form.get_text(), form["hx-confirm"]
    lag = form.get_text(" ", strip=True)
    assert all(x in lag for x in ("OSL 21:7", "OSL 23:2 st.2")), lag

    # B10: utlämnande till vårdnadshavaren har rätt skäl.
    overv = "Den som begär är mamma till eleven. Sekretessen gäller i regel inte mot vårdnadshavaren (12 kap. 3 § OSL)."
    r2 = _besluta(client, KARIN, typ="UTLAMNANDE", onskad_form="HAMTAS", sekretess_utlamnas="1", motivering=overv)
    assert r2.status_code == 200, r2.text
    besl = " ".join(_beslutstext(db, KARIN).split())
    assert "inte funnit något hinder" not in besl, besl
    assert "12 kap. 3 § OSL" in besl and "fortfarande sekretess mot andra" in besl and overv in besl, besl
    assert ELEV not in besl or "Begärda handlingar" in besl
