"""Acceptanstester för synk av Fråga AI (alla tre chattytor), handböcker, guider, rundtur, sidhjälp och uppdrag.

Plan: docs/plan/2026-12-09_fraga_ai_och_handbocker_synk.md (FA1–FA4, HB1–HB3).
Allt testas genom HTTP där användaren kan nå det (AGENTS.md T1) och med negativa rollkontroller (T3).
"""
import json
import os
import sqlite3
import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_chatt import FalskModell, _chatta_pa, _klicka_ja, _rakna, anrop, svar  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E401,E402

from diarium import chatt, porten as pt  # noqa: E402

ROT = Path(__file__).resolve().parent.parent


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


# --- FA1: Personalingångens chatt (porten_chatt + porten) ---------------------------------------

def test_porten_chatt_anteckning_lathund_och_min_sida(env, monkeypatch):
    client, db = env
    c = sqlite3.connect(db)
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'exempelskolan.se')")
    c.commit()
    c.close()
    falsk_post(monkeypatch)
    porten(client, "lisa.larare@exempelskolan.se")

    modell = FalskModell(
        anrop("visa_sida", lank="/lamna-in?val=anteckning"),
        svar("Jag har öppnat Tjänsteanteckning åt dig."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = client.post("/lamna-in/chat", data={"fraga": "Öppna tjänsteanteckning", "sida": "/lamna-in"})
    assert r.status_code == 200, r.text
    soup = BeautifulSoup(r.text, "html.parser")
    visa = soup.select_one("[data-visa]")
    assert visa is not None and visa["data-visa"] == "/lamna-in?val=anteckning", r.text

    # Startsidan, lathund och tjänst ska vara i synk med Personalingången.
    start_besk, _, _ = pt._sida_info("/lamna-in")
    assert "Tjänsteanteckning" in start_besk
    lathund_besk, _, _ = pt._sida_info("/lamna-in?val=lathund")
    assert "lathund" in lathund_besk.lower() or "Grönt" in lathund_besk
    tjanst_besk, _, _ = pt._sida_info("/lamna-in?val=tjanst")
    assert "Min sida" in tjanst_besk
    fil_besk, _, _ = pt._sida_info("/lamna-in?val=fil")
    assert "kamera" in fil_besk.lower()


# --- FA1–FA3: Diariets Fråga AI — sidkontext, READ-loggning, hinder och vantar_pa_mig -----------

def test_chatt_beslut_gallring_kalendarium_read_logg_och_hinder(env, monkeypatch):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    bid = _rakna(db, "SELECT MIN(id) FROM begaran")
    hid = _rakna(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL")
    aid = _rakna(db, "SELECT MIN(id) FROM arende WHERE typ = 'ARENDE'")

    # 1. /beslut/{id} får full begärankontext (tidigare saknades den helt!).
    modell = FalskModell(svar("Jag ser begäran på beslutssidan."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    assert _chatta_pa(client, "Vad gäller den här begäran?", f"/beslut/{bid}").status_code == 200
    sys_beslut = modell.sett[0]["messages"][0]["content"]
    assert "Uppgifter om begäran" in sys_beslut and '"handlingar"' in sys_beslut

    # 2. /gallring och /kalendarium får levande sammanhang + /ihp och /gallring accepteras av visa_sida.
    logga_in(client, "ADMIN")
    for vag, krav in (("/gallring", "stoppade"), ("/kalendarium", "arkivmyndighet")):
        modell = FalskModell(svar("Ok."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        assert _chatta_pa(client, "Vad ser du på sidan?", vag).status_code == 200
        assert krav in modell.sett[0]["messages"][0]["content"].lower(), (vag, krav)

    for lank in ("/ihp", "/gallring", "/kalendarium", "/tjanst", "/inlamningar", "/styrdokument"):
        modell = FalskModell(anrop("visa_sida", lank=lank), svar("Öppnar."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        el = BeautifulSoup(_chatta_pa(client, f"Öppna {lank}", "/").text, "html.parser").select_one("[data-visa]")
        assert el is not None and el["data-visa"] == lank, (lank, modell.verktygssvar())

    # 3. sida_hinder stoppar vanlig ADMIN från /sakerhetskopia och icke-ADMIN från /installningar/ihp.
    modell = FalskModell(anrop("visa_sida", lank="/sakerhetskopia"), svar("Inte tillåtet."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Öppna säkerhetskopia", "/")
    assert "fel" in json.loads(modell.verktygssvar()[0])

    logga_in(client, "BESLUTSFATTARE")
    modell = FalskModell(anrop("visa_sida", lank="/installningar/ihp"), svar("Inte tillåtet."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Öppna IHP-inställningar", "/")
    assert "fel" in json.loads(modell.verktygssvar()[0])

    # 4. las_sida loggar READ på handling, ärende och begäran/beslut utan personnamn (AL1–AL4).
    logga_in(client, "ADMIN")
    fore_read = _rakna(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell IN ('handling', 'arende', 'begaran')")
    modell = FalskModell(
        anrop("las_sida", lank=f"/handlingar/{hid}"),
        anrop("las_sida", lank=f"/arenden/{aid}"),
        anrop("las_sida", lank=f"/beslut/{bid}"),
        svar("Läst."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    assert _chatta_pa(client, "Läs sidorna", "/").status_code == 200
    efter_read = _rakna(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell IN ('handling', 'arende', 'begaran')")
    assert efter_read >= fore_read + 3, (fore_read, efter_read)

    # 5. vantar_pa_mig räknar inte EJ_ALLMAN och har nya heltalsnycklar.
    ej_id = _rakna(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL")
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET allman_status = 'EJ_ALLMAN' WHERE id = ?", (ej_id,))
    c.commit()
    c.close()
    modell = FalskModell(anrop("vantar_pa_mig"), svar("Klart."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Vad väntar?", "/")
    res = json.loads(modell.verktygssvar()[0])
    assert all(isinstance(v, int) and not isinstance(v, bool) for k, v in res.items() if k != "sidan"), res
    for nyckel in ("inlamningar_att_besluta", "tjanstebegaran_oppna", "taggforslag",
                   "kalendarium_snart", "gallring_redo", "overklaganden_aktiva"):
        assert nyckel in res, res
    faktiska = _rakna(db, "SELECT COUNT(*) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL "
                          "AND COALESCE(allman_status, '') != 'EJ_ALLMAN'")
    assert res["handlingar_att_granska"] == faktiska

    # 6. REVISOR-prompten motsäger inte längre sidkartan (beskriver Granskning / Sök utan att öppna chattverktyg).
    logga_in(client, "REVISOR")
    modell = FalskModell(svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Vad kan jag se?", "/")
    rev_sys = modell.sett[0]["messages"][0]["content"]
    assert "/granskning" in rev_sys and "#handlingslogg" in rev_sys
    assert "har inte tillgång till innehållet i diariet: inte sökningen" not in rev_sys


# --- FA4: Nya & utökade Ja/Nej-verktyg i diariets chatt + negativa rollkontroller ---------------

def test_chatt_nya_ja_nej_verktyg_och_rollgranser(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _rakna(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL AND gallringsstopp_at IS NULL")
    aid = _rakna(db, "SELECT MIN(id) FROM arende WHERE status = 'OPPEN' AND typ = 'ARENDE'")
    rita_id = _rakna(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1")

    # 1. gallringsstopp (sätt + häv) på handling genom Ja/Nej.
    modell = FalskModell(anrop("gallringsstopp", atgard="satt", typ="TILLSYN", skal="Skolinspektionens tillsyn"), svar("Vill du sätta stopp?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Sätt gallringsstopp för tillsyn", f"/handlingar/{hid}")
    assert _rakna(db, "SELECT gallringsstopp_at FROM handling WHERE id = ?", hid) is None
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT gallringsstopp_typ FROM handling WHERE id = ?", hid) == "TILLSYN"

    modell = FalskModell(anrop("gallringsstopp", atgard="hav"), svar("Vill du häva stoppet?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Häv gallringsstoppet", f"/handlingar/{hid}")
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT gallringsstopp_at FROM handling WHERE id = ?", hid) is None

    # 2. begransa_behandling (GDPR art. 18 sätt + häv) på handling genom Ja/Nej.
    modell = FalskModell(anrop("begransa_behandling", atgard="satt", skal="Invändning om riktighet"), svar("Begränsa?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Begränsa behandling enligt art 18", f"/handlingar/{hid}")
    assert _rakna(db, "SELECT begransad_at FROM handling WHERE id = ?", hid) is None
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT begransad_at FROM handling WHERE id = ?", hid) is not None

    modell = FalskModell(anrop("begransa_behandling", atgard="hav"), svar("Ta bort begränsning?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Häv begränsningen", f"/handlingar/{hid}")
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT begransad_at FROM handling WHERE id = ?", hid) is None

    # 3. skapa_arende med typ GDPR_RADERING.
    modell = FalskModell(anrop("skapa_arende", rubrik="Radering begäran 2027", typ="GDPR_RADERING"), svar("Skapa?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Skapa raderingsärende", "/")
    ja = _klicka_ja(client, r.text)
    assert ja.status_code == 200
    ny_aid = ja.json()["id"]
    assert _rakna(db, "SELECT typ FROM arende WHERE id = ?", ny_aid) == "GDPR_RADERING"

    # 4. skapa_uppgift och tilldela_arende på /arenden/{aid}.
    modell = FalskModell(anrop("skapa_uppgift", text="Kontrollera bilaga", ansvarig=str(rita_id), senast="2027-02-01"), svar("Lägg till?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Lägg till uppgift", f"/arenden/{aid}")
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND text = 'Kontrollera bilaga'", aid) == 1

    modell = FalskModell(anrop("tilldela_arende", ansvarig_id=rita_id, tidsmal_at="2027-03-01"), svar("Tilldela?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Tilldela mig ärendet", f"/arenden/{aid}")
    assert _klicka_ja(client, r.text).status_code == 200
    assert _rakna(db, "SELECT tilldelad_id FROM arende WHERE id = ?", aid) == rita_id

    # 5. kalendarium_atgard (arkivmyndighet) för ADMIN — T3: nekas för BESLUTSFATTARE och REVISOR.
    modell = FalskModell(anrop("kalendarium_atgard", atgard="arkivmyndighet_klar", notering="Samråd hållit"), svar("Klarmarkera?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Markera samråd med arkivmyndigheten som klart", "/kalendarium")
    assert _klicka_ja(client, r.text).status_code == 200
    assert "Samråd hållit" in (_rakna(db, "SELECT varde FROM installning WHERE nyckel = 'arkivmyndighet_kontaktad'") or "")

    # 6. gdpr_forlang på en GDPR-begäran (skapa via registrera_begaran med kanal=BREV först!).
    modell = FalskModell(anrop("registrera_begaran", text="Registerutdrag per brev", kanal="BREV", typ="GDPR"), svar("Registrera?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Registrera GDPR-begäran per brev", "/")
    ja_b = _klicka_ja(client, r.text)
    assert ja_b.status_code == 200
    gdpr_bid = ja_b.json()["id"]
    assert _rakna(db, "SELECT kanal FROM begaran WHERE id = ?", gdpr_bid) == "BREV"

    modell = FalskModell(anrop("gdpr_forlang", skal="Omfattande arkivsökning"), svar("Förlänga?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Förläng GDPR-tidsfristen", f"/begaran/{gdpr_bid}")
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT forlangd_at FROM begaran WHERE id = ?", gdpr_bid) is not None

    # 7. andra_handling accepterar upprattad_av.
    modell = FalskModell(anrop("andra_handling", upprattad_av="Rektor"), svar("Ändra?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Sätt upprättad av till Rektor", f"/handlingar/{hid}")
    assert _klicka_ja(client, r.text).status_code == 200
    assert _rakna(db, "SELECT upprattad_av FROM handling WHERE id = ?", hid) == "Rektor"

    # 8. T3: REVISOR nekas alla nya skrivverktyg; BESLUTSFATTARE nekas kalendarium_atgard.
    logga_in(client, "BESLUTSFATTARE")
    modell = FalskModell(anrop("kalendarium_atgard", atgard="arkivmyndighet_klar"), svar("Nej."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Klarmarkera arkivmyndighet", "/kalendarium")
    assert "inte tillåtet" in modell.verktygssvar()[0]

    logga_in(client, "REVISOR")
    modell = FalskModell(
        anrop("gallringsstopp", atgard="satt", typ="TILLSYN", skal="Test"),
        anrop("begransa_behandling", atgard="satt", skal="Test"),
        anrop("skapa_uppgift", text="X", ansvarig=str(rita_id), senast="2027-01-01"),
        svar("Nej."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Ändra", "/")
    assert all("inte tillåtet" in x for x in modell.verktygssvar())


# --- FA2–FA4: EHT-chatten — nya sidor, READ-loggning, isolerad hjalp_sok och nya verktyg --------

def test_eht_chatt_sidor_read_logg_hjalp_och_nya_verktyg(env, monkeypatch):
    client, db = env
    logga_in(client, "EHT")
    eva_id = _rakna(db, "SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1")
    elev_id = _rakna(db, "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT 1")
    personal_id = _rakna(db, "SELECT id FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 ORDER BY id LIMIT 1")

    # 1. visa_sida godtar /eht/statistik och /tjanst; hjalp_sok ger bara EHT-handboken (aldrig admin!).
    modell = FalskModell(
        anrop("visa_sida", lank="/eht/statistik"),
        anrop("hjalp_sok", fraga="kränkande behandling elevärende"),
        svar("Öppnade statistik."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Visa EHT-statistik och hjälp om elevärende", "/eht")
    assert r.status_code == 200
    assert BeautifulSoup(r.text, "html.parser").select_one("[data-visa]")["data-visa"] == "/eht/statistik"
    hjalp_res = json.loads(modell.verktygssvar()[1])
    assert hjalp_res and all(h["lank"].startswith("/hjalp/handbok/eht") for h in hjalp_res), hjalp_res

    # 2. skapa_elevarende skapar elevärende efter Ja (och nekar diarietyp som TILLSYN!).
    modell = FalskModell(
        anrop("skapa_elevarende", typ="TILLSYN", rubrik="Otillåten typ"),
        anrop("skapa_elevarende", typ="FRANVARO", rubrik="Frånvaroutredning 8B", person_id=elev_id),
        svar("Vill du skapa elevärendet?"),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Skapa ett frånvaroärende", "/eht")
    assert "fel" in json.loads(modell.verktygssvar()[0])
    ja = _klicka_ja(client, r.text)
    assert ja.status_code == 200
    eht_aid = ja.json()["id"]
    assert _rakna(db, "SELECT typ FROM arende WHERE id = ?", eht_aid) == "FRANVARO"

    # 3. las_elevarende loggar READ på arende i audit_logg (AL1–AL4).
    fore = _rakna(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = ?", str(eht_aid))
    modell = FalskModell(anrop("las_elevarende", id=eht_aid), svar("Läst."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Läs ärendet", "/eht")
    efter = _rakna(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'READ' AND tabell = 'arende' AND rad_id = ?", str(eht_aid))
    assert efter == fore + 1

    # 4. tilldela_arende och lagg_till_uppgift (till personal via person_id) på /eht/arenden/{id}.
    modell = FalskModell(
        anrop("tilldela_arende", ansvarig_id=eva_id, tidsmal_at="2027-04-01"),
        anrop("lagg_till_uppgift", text="Följ upp i klassrummet", person_id=personal_id, senast="2027-04-05"),
        svar("Bekräfta gärna."),
    )
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Tilldela och lägg till uppgift till lärare", f"/eht/arenden/{eht_aid}")
    forms = BeautifulSoup(r.text, "html.parser").select("form.chatt-bekrafta")
    assert len(forms) == 2, (r.text, modell.verktygssvar())
    for f in forms:
        data = {i["name"]: i["value"] for i in f.select("input[type=hidden]")}
        resp = client.post(f["action"], data=data, headers={**_csrf(client), "HX-Request": "true"})
        assert resp.status_code in (200, 204), (f["action"], resp.status_code, resp.text)
    assert _rakna(db, "SELECT tilldelad_id FROM arende WHERE id = ?", eht_aid) == eva_id
    assert _rakna(db, "SELECT ansvarig_person_id FROM arende_uppgift WHERE arende_id = ? AND text = 'Följ upp i klassrummet'",
                  eht_aid) == personal_id

    # 5. Sidkontext på /eht/personer/{id} skickas med, och Diariet nämns aldrig före Vad du inte kan göra.
    modell = FalskModell(svar("Ok."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    _chatta_pa(client, "Vem är det här?", f"/eht/personer/{elev_id}")
    sys_p = modell.sett[0]["messages"][0]["content"]
    assert f"/eht/personer/{elev_id}" in sys_p
    assert "Diariet" not in sys_p.split("## Vad du inte kan göra")[0].replace("Autodiarium", "")


# --- HB1–HB3: Handböcker, guider, rundtur, sidhjälp, AI-uppdrag och referensdokumentation -------

def test_handbocker_guider_tur_och_uppdrag_synk(env):
    client, _ = env
    las = lambda rel: (ROT / rel).read_text(encoding="utf-8")

    # P0-fixar: inga gamla felaktiga påståenden kvar!
    pu = las("src/diarium/content/externa/personuppgifter.md")
    assert "spärras den från AI-stöd och utlämnande" not in pu
    # Granskningen 2026-12-09: "inte till kammarrätten" lät som att en annan domstol gick. Hos en enskild huvudman går
    # beslutet inte att överklaga alls (7 kap. 2 § dataskyddslagen gäller bara myndigheter).
    assert "**inte** överklagas (7 kap. 2 § dataskyddslagen gäller bara myndigheter)" in pu and "IMY" in pu
    assert "till kammarrätten" not in pu

    styrdok = las("src/diarium/content/handbok/admin_styrdokument.md")
    assert "registratorn granskar och verkställer gallringen" not in styrdok
    assert "gallringsstopp" in styrdok.lower()
    assert "arkivmyndighet" in styrdok.lower()
    assert "9" in styrdok and "3.2" in styrdok

    bf = las("src/diarium/content/handbok/beslutsfattare.md")
    assert "Efter beslutet skickar du handlingarna" not in bf
    assert "hur datum visas" not in bf
    assert "kammarrätten" in bf and "10 kap. 14 §" in bf
    assert "gallringsstopp" in bf.lower()
    assert "Byt lagrum" in bf

    ab = las("src/diarium/content/handbok/admin_begaran.md")
    assert "kammarrätten" in ab and "10 kap. 14 §" in ab and ("GDPR_RADERING" in ab or "radering" in ab.lower())
    assert "fullmakt" in ab.lower() and "Skatteverket" in ab

    ar = las("src/diarium/content/handbok/admin_rutin.md")
    assert "kamera" in ar.lower() and "tjänsteanteckning" in ar.lower() and "gallringsstopp" in ar.lower()

    ad = las("src/diarium/content/handbok/admin_drift.md")
    assert "semesterläge" in ad.lower() and "csv" in ad.lower() and "åtkomstlogg" in ad.lower()

    anst = las("src/diarium/content/handbok/anstallda.md")
    assert "Dina begäranden och inlämningar" not in anst
    assert "Skanna med kamera" in anst and "Min sida" in anst

    eht_hb = las("src/diarium/content/handbok/eht.md")
    assert "7 kap. 22 §" in eht_hb and "semesterläge" in eht_hb.lower() and "åtkomstlogg" in eht_hb.lower()

    huv = las("src/diarium/content/handbok/huvudman.md")
    assert "eget jäv" in huv.lower() and "styrelsepaket" in huv.lower()

    rev = las("src/diarium/content/handbok/revisor.md")
    assert "Regelefterlevnad och tillsyn" in rev and "Loggen för handlingen" in rev and "gallringsstopp" in rev.lower()

    onb = las("src/diarium/content/onboarding.md")
    assert "Elevhälsoteamet" in onb and "Huvudman" in onb and "Personalingång" in onb

    # tur.py: beslutsfattaren skickar inte svaret automatiskt vid Fatta beslut.
    logga_in(client, "BESLUTSFATTARE")
    bf_tur = " ".join(s["text"] for s in client.get("/api/tur").json()["steg"])
    assert "och svaret skickas." not in bf_tur

    # guide.py: /installningar nämner inte taggar; /sa-arbetar-vi har alla roller; /gallring & /kalendarium har sidhjälp.
    logga_in(client, "ADMIN")
    assert "taggar" not in client.get("/api/sidhjalp", params={"sida": "/installningar"}).json()["sida"]["text"].lower()
    assert "gallringsstopp" in client.get("/api/sidhjalp", params={"sida": "/gallring"}).json()["sida"]["text"].lower()
    assert "arkivmyndighet" in client.get("/api/sidhjalp", params={"sida": "/kalendarium"}).json()["sida"]["text"].lower()
    sa_html = client.get("/sa-arbetar-vi").text
    assert "Elevhälsoteamet" in sa_html and "Huvudman" in sa_html and "Systemadmin" in sa_html

    # uppdrag/*.md: inga avhuggna meningar, och G50 + gallringsstopp finns med.
    osak = las("src/diarium/content/uppdrag/osakerhet_och_eskalering.md")
    assert "använd\n" not in osak and "Använd vid osäkert lagrum" not in osak
    s16d = las("src/diarium/content/uppdrag/sammanstallning_16d.md")
    assert "Från 2029:\n" not in s16d and "Inget sekretessprövning" not in s16d
    gdpr_u = las("src/diarium/content/uppdrag/gdpr_begaran.md")
    assert "Registreringsutdrag" not in gdpr_u and "Inget identitetskontroll" not in gdpr_u and "kammarrätten" in gdpr_u
    gall_u = las("src/diarium/content/uppdrag/gallring.md")
    assert "gallringsstopp" in gall_u.lower()

    # Referens- & förklaringsdokumentation i synk.
    roles = las("docs/reference/roles.md")
    assert "confirms with their own login code" not in roles and "gallringsstopp" in roles.lower()
    priv = las("docs/explanation/privacy.md")
    assert "gallringsstopp" in priv.lower() and "READ" in priv


# --- Granskning 2026-12-07: tilldela_arende ändrar bara det som modellen anger --------------------------------

def _ja_pa(client, monkeypatch, sida, **args):
    modell = FalskModell(anrop("tilldela_arende", **args), svar("Bekräfta gärna."))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Ändra ansvarig eller tidsmål", sida)
    fraga = BeautifulSoup(r.text, "html.parser").select_one("form.chatt-bekrafta")
    assert fraga is not None, (r.text, modell.verktygssvar())
    assert _klicka_ja(client, r.text).status_code == 200
    return fraga.get_text(" ", strip=True)


def test_tilldela_arende_behaller_det_som_inte_namns(env, monkeypatch):
    """Ett Ja på "tilldela till X" fick inte tyst ta bort tidsmålet, och "ändra tidsmålet" fick inte ta bort den
    ansvariga. Bara ansvarig_id 0 tar bort ansvarig, och frågan säger det."""
    client, db = env
    for roll, sida_mall in (("ADMIN", "/arenden/{}"), ("EHT", "/eht/arenden/{}")):
        logga_in(client, roll)
        if roll == "ADMIN":
            aid = _rakna(db, "SELECT MIN(id) FROM arende WHERE status = 'OPPEN' AND typ = 'ARENDE'")
        else:
            ny = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro att utreda"},
                             headers=_csrf(client))
            assert ny.status_code == 200, ny.text
            aid = ny.json()["id"]
        sida = sida_mall.format(aid)
        uid = _rakna(db, "SELECT id FROM anvandare WHERE roll = ? ORDER BY id LIMIT 1", roll)
        _ja_pa(client, monkeypatch, sida, ansvarig_id=uid, tidsmal_at="2027-05-03")
        _ja_pa(client, monkeypatch, sida, ansvarig_id=uid)
        assert _rakna(db, "SELECT tidsmal_at FROM arende WHERE id = ?", aid) == "2027-05-03", roll
        _ja_pa(client, monkeypatch, sida, tidsmal_at="2027-06-01")
        assert _rakna(db, "SELECT tilldelad_id FROM arende WHERE id = ?", aid) == uid, roll
        assert _rakna(db, "SELECT tidsmal_at FROM arende WHERE id = ?", aid) == "2027-06-01", roll
        fraga = _ja_pa(client, monkeypatch, sida, ansvarig_id=0)
        assert "ta bort ansvarig" in fraga, fraga
        assert _rakna(db, "SELECT tilldelad_id FROM arende WHERE id = ?", aid) is None, roll
        assert _rakna(db, "SELECT tidsmal_at FROM arende WHERE id = ?", aid) == "2027-06-01", roll


def test_chatt_pa_elevarende_i_diariet_visar_inte_ehts_arbete(env, monkeypatch):
    """Sidan /arenden/{id} visar inte uppgifterna eller avslutsanteckningen i ett elevärende för registratorn och
    rektorn (E4; de finns i EHT). Chatten på sidan fick inte heller dem (granskning 2026-12-09)."""
    client, db = env
    logga_in(client, "EHT")
    ny = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro att utreda"}, headers=_csrf(client))
    assert ny.status_code == 200, ny.text
    aid = ny.json()["id"]
    eva = _rakna(db, "SELECT id FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1")
    assert client.post(f"/api/arenden/{aid}/tilldela", data={"tilldelad_id": str(eva)},
                       headers=_csrf(client)).status_code == 200
    uppgift = _rakna(db, "SELECT text FROM arende_uppgift WHERE arende_id = ? ORDER BY id LIMIT 1", aid)
    assert uppgift
    for roll in ("ADMIN", "BESLUTSFATTARE"):
        logga_in(client, roll)
        sida = client.get(f"/arenden/{aid}").text
        assert uppgift not in sida, roll
        modell = FalskModell(svar("Ok."))
        monkeypatch.setattr(chatt, "anropa_llm", modell)
        assert _chatta_pa(client, "Vad har gjorts i ärendet?", f"/arenden/{aid}").status_code == 200
        sys_ = modell.sett[0]["messages"][0]["content"]
        assert "Uppgifter om ärendet" in sys_, roll
        assert uppgift not in sys_ and "avslut_anteckning" not in sys_, roll


def test_gallringsstopp_i_chatten_har_samma_typer_som_diariet(env, monkeypatch):
    """Verktyget erbjöd UTREDNING, som diariet inte tar emot, och saknade BEGARAN (granskning 2026-12-09)."""
    from diarium import service
    client, db = env
    logga_in(client, "ADMIN")
    hid = _rakna(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL AND gallringsstopp_at IS NULL")
    modell = FalskModell(anrop("gallringsstopp", atgard="satt", typ="BEGARAN", skal="Överklagandet är inte avgjort"),
                         svar("Vill du sätta stopp?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Sätt gallringsstopp, överklagandet pågår", f"/handlingar/{hid}")
    verktyg = {t["function"]["name"]: t["function"] for t in modell.sett[0]["tools"]}
    typer = verktyg["gallringsstopp"]["parameters"]["properties"]["typ"]["enum"]
    assert set(typer) == set(service.GALLRINGSSTOPP_TYPER)
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT gallringsstopp_typ FROM handling WHERE id = ?", hid) == "BEGARAN"


def test_kalendarium_i_chatten_kan_upprepa_handelsen(env, monkeypatch):
    """Verktyget skickade upprepning som "AR"/"HALVAR"/"KVARTAL", men kalendariet tar månader (0, 12, 24, 36, 60):
    Ja gav fel och händelsen sparades inte (granskning 2026-12-09)."""
    from diarium import kalendarium
    client, db = env
    logga_in(client, "ADMIN")
    modell = FalskModell(anrop("kalendarium_atgard", atgard="lagg_till", titel="Se över avtalet med städfirman",
                               datum="2027-03-01", upprepa=12), svar("Vill du lägga till händelsen?"))
    monkeypatch.setattr(chatt, "anropa_llm", modell)
    r = _chatta_pa(client, "Påminn mig varje år om städavtalet", "/kalendarium")
    verktyg = {t["function"]["name"]: t["function"] for t in modell.sett[0]["tools"]}
    upprepa = verktyg["kalendarium_atgard"]["parameters"]["properties"]["upprepa"]["enum"]
    assert set(upprepa) == set(kalendarium.UPPREPA)
    assert "varje år" in r.text
    assert _klicka_ja(client, r.text).status_code in (200, 204)
    assert _rakna(db, "SELECT upprepa_manader FROM kalender WHERE titel = 'Se över avtalet med städfirman'") == 12
