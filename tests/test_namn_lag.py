"""Namn och lagen (L1–L5 i docs/plan/2026-11-13_utgaende_texter.md; användaren 2026-11-15: "c, yes to all").

L1 Diarieutdraget i en begäran prövas som delvis sekretess när något i det är dolt, med lagrum och besvärshänvisning.
   Beslutsfattaren kan välja att visa avsändare och mottagare i elevärenden.
L2 Den som begär uppgifter om sig själv (12 kap. 1 § OSL) får dem bara mot legitimation, som vårdnadshavaren.
L3 AI-stödets regler anger stycket i 23 kap. 2 § OSL, och ett namn i en vanlig handling är offentligt.
L4 Ett namn i övervägandena spärrar inte beslutet när prövningen bygger på 12 kap. 1 eller 3 § OSL.
L5 Beslutet behåller namnen i begärans text när prövningen bygger på 12 kap. 1 eller 3 § OSL.

Prövningen i begäran skrivs här med service.begaran_foresla som AI-stödet: det är vad verktyget begaran_foresla gör.
Ett ärende blir ett elevärende med SQL, som i test_namn_ut (elevhälsans väg skapar samma sak)."""
import json
import sqlite3
from pathlib import Path

from bs4 import BeautifulSoup

from test_ui_flows import KOD, env, htmx_post, logga_in, rader  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "src" / "diarium" / "content"
JOURNALIST = 1  # offentliga handlingar, personen vill ha e-post
KARIN = 3  # utredningen om en elev: markerad handling, prövningen bygger på 12 kap. 3 § OSL
ELEV = "Vera Vaskadotter"  # en elev i registret (7A)
NEUTRAL = "Den andra elevens namn maskas."
TILL_VH = ("Den som begär är mamma till eleven. Sekretessen gäller i regel inte mot vårdnadshavaren "
           "(12 kap. 3 § OSL). Den andra elevens namn maskas.")


def _c(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers=_h(client), follow_redirects=False)


def _provning(db, bid, motivering):
    """Som AI-stödets verktyg begaran_foresla: prövningen av utredningen i begäran."""
    from diarium.service import begaran_foresla
    c = _c(db)
    hid = c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ? AND status = 'DELVIS'", (bid,)).fetchone()[0]
    begaran_foresla(c, bid, [{"handling_id": hid, "status": "DELVIS", "lagrum": "OSL 23:2 st.2", "motivering": motivering}])
    c.close()


def _masker(db, bid):
    return [r[0] for r in sqlite3.connect(db).execute(
        "SELECT m.id FROM maskning m JOIN fil f ON f.id = m.fil_id JOIN begaran_handling bh ON bh.handling_id = f.handling_id "
        "WHERE bh.begaran_id = ? AND m.status = 'FORSLAG'", (bid,))]


def _besluta(client, bid, **extra):
    """Det beslutsvyn skickar (filerna tas på servern från begäran)."""
    data = {"typ": "DELVIS_AVSLAG", "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1",
            "motivering": "Prövat.", "step_up": KOD["BESLUTSFATTARE"][1], **extra}
    from urllib.parse import urlencode
    return client.post(f"/api/begaran/{bid}/beslut", content=urlencode(data, doseq=True),
                       headers={**_h(client), "Content-Type": "application/x-www-form-urlencoded"}, follow_redirects=False)


def _beslutstext(db, bid):
    return rader(db, f"SELECT f.extraherad_text FROM beslut b JOIN fil f ON f.id = b.dokument_fil_id WHERE b.arende_id = "
                     f"(SELECT arende_id FROM begaran WHERE id = {bid}) ORDER BY b.id DESC LIMIT 1") or ""


def _elevhalsa(db):
    """Frånvaroanmälans ärende blir elevhälsans ärende. Returnerar avsändarens namn."""
    c = _c(db)
    h = c.execute("SELECT h.id, h.arende_id, h.avsandare FROM handling h JOIN arende a ON a.id = h.arende_id "
                  "WHERE h.beskrivning LIKE 'Frånvaroanmälan%'").fetchone()
    c.execute("UPDATE arende SET typ = 'ELEVHALSA' WHERE id = ?", (h["arende_id"],))
    c.commit()
    c.close()
    return h["avsandare"].split("<")[0].strip()


def _utdraget(db, bid):
    c = _c(db)
    r = c.execute("SELECT bh.*, f.id AS fil_id, f.extraherad_text FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
                  "JOIN fil f ON f.handling_id = h.id AND f.roll = 'ORIGINAL' WHERE bh.begaran_id = ? "
                  "AND h.beskrivning LIKE 'Diarieutdrag%'", (bid,)).fetchone()
    c.close()
    return dict(r) if r else None


# ---------------------------------------------------------------------------------------------------------------- L1

def test_l1_diarieutdraget_provas_som_delvis_sekretess(env):
    client, db = env
    elev_avs = _elevhalsa(db)
    gdpr_avs = rader(db, "SELECT h.avsandare FROM handling h JOIN arende a ON a.id = h.arende_id WHERE a.typ = 'BEGARAN_GDPR'")
    logga_in(client, "BESLUTSFATTARE")
    r = _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag")
    assert r.status_code == 200, r.text
    u = _utdraget(db, JOURNALIST)
    text = u["extraherad_text"] or ""
    assert elev_avs not in text and gdpr_avs.split("<")[0].strip() not in text and "[sekretess]" in text
    # Prövningen av utdraget: delvis sekretess, med lagrummen för det som är dolt och en motivering.
    from diarium.katalog import LAGRUM
    assert u["status"] == "DELVIS" and u["lagrum"] in LAGRUM, u
    m = u["motivering"] or ""
    assert "OSL 23:2)" in m and "OSL 21:7" in m and "OSL 23:2 st.2" in m, m
    assert "elevhälsa" in m and "[sekretess]" in m, m
    # Det dolda finns inte i filen: utlämnandet är inte känsligt, och e-post går.
    from diarium import leverans
    c = _c(db)
    assert leverans.kanslig_utlamning(c, JOURNALIST, "DELVIS_AVSLAG", [u["fil_id"]], []) == []
    assert not leverans.fragan_kravs(c, JOURNALIST, "DELVIS_AVSLAG", [u["fil_id"]])
    c.close()
    # Beslutet: förslaget är delvis utlämnande, och beslutet har lagrummen och besvärshänvisningen.
    html = client.get(f"/beslut/{JOURNALIST}").text
    s = BeautifulSoup(html, "html.parser")
    vald = s.select_one(f"form[hx-post='/api/begaran/{JOURNALIST}/beslut'] input[name=typ][checked]")
    assert vald and vald["value"] == "DELVIS_AVSLAG", vald
    assert not s.select_one("select[name=sekretess_utlamnas]"), "inget lämnas ut som har sekretess"
    el = s.find(attrs={"hx-post": f"/api/begaran/{JOURNALIST}/beslut"})
    r = htmx_post(client, html, el, kod=KOD["BESLUTSFATTARE"][1])
    assert r.status_code == 200, r.text
    besl = " ".join(_beslutstext(db, JOURNALIST).split())
    assert "Så överklagar du" in besl, besl
    assert "21 kap. 7 §" in besl and "23 kap. 2 §" in besl, besl
    assert "Diarieutdrag" in besl.split("Lämnas inte ut")[1].split("##")[0], "utdraget står bland det som inte lämnas ut"
    assert rader(db, f"SELECT onskad_form FROM begaran WHERE id = {JOURNALIST}") == "EPOST", "e-post går fortfarande"
    c = _c(db)
    assert leverans.begaran_kanslig(c, JOURNALIST) == []
    c.close()


def test_l1_beslutsfattaren_kan_visa_parterna_i_elevarenden(env):
    client, db = env
    elev_avs = _elevhalsa(db)
    gdpr_avs = rader(db, "SELECT h.avsandare FROM handling h JOIN arende a ON a.id = h.arende_id "
                         "WHERE a.typ = 'BEGARAN_GDPR'").split("<")[0].strip()
    dold_avs = rader(db, "SELECT avsandare FROM handling WHERE sekretess_falt LIKE '%avsandare%' "
                         "AND allman_status != 'EJ_ALLMAN' ORDER BY id LIMIT 1").split("<")[0].strip()
    # Negativt: registratorn utan beslutsrätt ser inte valet och får inte göra det.
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/begaran/{JOURNALIST}").text, "html.parser")
    form = s.select_one(f"form[hx-post='/api/begaran/{JOURNALIST}/diarieutdrag']")
    assert form and not form.select_one("input[name=visa_parter]")
    r = _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag", {"visa_parter": "1"})
    assert r.status_code == 403, r.text
    client.cookies.clear()
    # Beslutsfattaren ser valet på sidan där utdraget görs, och väljer det.
    logga_in(client, "BESLUTSFATTARE")
    html = client.get(f"/begaran/{JOURNALIST}").text
    s = BeautifulSoup(html, "html.parser")
    form = s.select_one(f"form[hx-post='/api/begaran/{JOURNALIST}/diarieutdrag']")
    ruta = form.select_one("input[name=visa_parter]")
    assert ruta and ruta.get("type") == "checkbox" and not ruta.has_attr("checked"), "dölja är förvalt"
    assert "kan antas" in form.get_text(" ", strip=True)
    r = htmx_post(client, html, form)  # rutan ikryssad, som när beslutsfattaren väljer den
    assert r.status_code == 200, r.text
    u = _utdraget(db, JOURNALIST)
    text = u["extraherad_text"] or ""
    assert elev_avs in text, "avsändaren i elevärendet syns"
    assert gdpr_avs not in text and dold_avs not in text, "GDPR-begäran och fält som är dolda var för sig döljs ändå"
    assert u["status"] == "DELVIS" and "OSL 21:7" in u["motivering"] and "elevhälsa" not in u["motivering"], u
    efter = rader(db, "SELECT efter FROM audit_logg WHERE tabell = 'begaran' AND efter LIKE '%visa_parter%' ORDER BY id DESC LIMIT 1")
    assert efter and json.loads(efter)["visa_parter"] is True
    assert elev_avs not in efter, "inga namn i loggen"


# ---------------------------------------------------------------------------------------------------------------- L2

def test_l2_till_mottagaren_kanner_igen_den_enskilde_sjalv():
    from diarium.leverans import till_mottagaren as t
    for ja in ("12 kap. 1 § OSL", "enligt 12 kap 1 §", "OSL 12:1", "Sekretessen gäller inte mot den enskilde själv.",
               "Personen begär sina egna uppgifter.", "12 kap. 3 § OSL", "vårdnadshavaren"):
        assert t(ja), ja
    for nej in ("12 kap. 2 § OSL", "12 kap. 10 §", "112 kap. 1 §", "kl. 12:15", "OSL 12:10", "OSL 21:1",
                "Den enskilde kan lida men.", "uppgifter om en annan elev"):
        assert not t(nej), nej


def test_l2_den_som_fragar_om_sig_sjalv_far_inte_svaret_med_e_post(env):
    client, db = env
    _provning(db, KARIN, NEUTRAL)
    logga_in(client, "BESLUTSFATTARE")
    masker = _masker(db, KARIN)
    assert masker
    r = _besluta(client, KARIN, maskning_ids=masker, onskad_form="EPOST", sekretess_utlamnas="0",
                 motivering="Personen begär sina egna uppgifter. Sekretessen gäller inte mot den enskilde själv "
                            "(12 kap. 1 § OSL). Den andra elevens namn maskas.")
    assert r.status_code == 400 and "12 kap. 1 §" in r.json()["detail"], r.text
    assert rader(db, "SELECT COUNT(*) FROM beslut") == 0
    # Prövningen i begäran bygger på 12 kap. 1 §: på sidan Beslut är ja förvalt, och texten nämner paragrafen.
    _provning(db, KARIN, "Personen begär uppgifter om sig själv (12 kap. 1 § OSL). Den andra elevens namn maskas.")
    s = BeautifulSoup(client.get(f"/beslut/{KARIN}").text, "html.parser")
    assert s.select_one("select[name=sekretess_utlamnas] option[selected]")["value"] == "1"
    assert "12 kap. 1 §" in s.select_one(f"#sekretess-hjalp{KARIN}").get_text()
    r = _besluta(client, KARIN, maskning_ids=masker, onskad_form="EPOST", sekretess_utlamnas="0")
    assert r.status_code == 400 and "12 kap. 1 §" in r.json()["detail"], r.text
    # Kontroll: bygger varken prövningen eller beslutet på vem som begär, och allt är maskat, går e-post.
    _provning(db, KARIN, NEUTRAL)
    r = _besluta(client, KARIN, maskning_ids=masker, onskad_form="EPOST", sekretess_utlamnas="0")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT onskad_form FROM begaran WHERE id = {KARIN}") == "EPOST"


# Fel i demovideon 2026-12-07: AI-stödet skrev att begäran INTE kom från vårdnadshavaren, och hela texten räknades
# ändå som att prövningen bygger på 12 kap. 3 § OSL. Då stoppades e-post fast allt med sekretess var maskat.
INTE_VH = ("Handlingen innehåller uppgifter om en elevs diagnos. Eftersom begäran inte är från vårdnadshavaren (och vi "
           "inte efterforskar vem som begär) ska uppgifter som kan identifiera eleven maskas.")


def test_l2_till_mottagaren_nej_nar_den_som_begar_inte_ar_vardnadshavare():
    from diarium.leverans import till_mottagaren as t
    for nej in (INTE_VH, "Den som begär är inte vårdnadshavare.", "Begäran kommer inte från elevens vårdnadshavare.",
                "Det är ingen vårdnadshavare som begär handlingen."):
        assert not t(nej), nej
    # Det som säger att sekretessen inte gäller mot vårdnadshavaren eller personen själv räknas som förut.
    for ja in (TILL_VH, "Sekretessen gäller inte mot vårdnadshavaren.", "Sekretessen gäller inte mot den enskilde själv.",
               "Begäran är inte från en journalist utan från vårdnadshavaren.",
               "Begäran är inte från vårdnadshavaren. Personen begär sina egna uppgifter."):
        assert t(ja), ja


def test_l2_e_post_gar_nar_provningen_sager_att_det_inte_ar_vardnadshavaren(env):
    client, db = env
    _provning(db, KARIN, INTE_VH)
    logga_in(client, "BESLUTSFATTARE")
    masker = _masker(db, KARIN)
    assert masker
    s = BeautifulSoup(client.get(f"/beslut/{KARIN}").text, "html.parser")
    vald = s.select_one("select[name=sekretess_utlamnas] option[selected]")
    assert vald is None or vald["value"] != "1", "prövningen bygger inte på vem som begär: ja är inte förvalt"
    r = _besluta(client, KARIN, maskning_ids=masker, onskad_form="EPOST", sekretess_utlamnas="0")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT onskad_form FROM begaran WHERE id = {KARIN}") == "EPOST"


def test_l2_ai_stodets_regler_har_den_enskilde_sjalv():
    from diarium import agent
    for p in ("uppdrag/provning_och_maskning.md", "uppdrag/begaran_tf.md", "chatt.md"):
        t = (CONTENT / p).read_text(encoding="utf-8")
        assert "12 kap. 1 §" in t and "legitimation" in t, p
    assert "12 kap. 1 §" in agent.VARDNADSHAVARE and "12 kap. 3 § OSL" in agent.VARDNADSHAVARE


# ---------------------------------------------------------------------------------------------------------------- L3

def test_l3_tre_nivaer_och_stycket_anges_alltid():
    from diarium import agent
    from diarium.katalog import LAGRUM
    st3 = LAGRUM["OSL 23:2 st.3"]
    assert st3["skaderekvit"] == "rakt" and "särskild anledning" in (st3["skyddar"] + st3["galler_inte"])
    for p in ("uppdrag/provning_och_maskning.md", "uppdrag/begaran_tf.md"):
        t = (CONTENT / p).read_text(encoding="utf-8")
        assert '"lagrum": "OSL 23:2"}' not in t, f"{p}: exemplet anger stycket"
        assert "OSL 23:2 st.2" in t and "OSL 23:2 st.3" in t and "särskild anledning" in t, p
        assert "skyddad identitet" in t and "offentligt" in t, p
    for kod in ("OSL 23:2 st.2", "OSL 23:2 st.3", "särskild anledning", "första stycket"):
        assert kod in agent.BEGARAN_SYSTEM, kod


# ---------------------------------------------------------------------------------------------------------------- L4 och L5

def test_l4_namnet_spärrar_inte_nar_provningen_bygger_pa_12_kap(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    masker = _masker(db, KARIN)
    overv = f"Uppgifterna om {ELEV} lämnas ut till vårdnadshavaren. Den andra elevens namn maskas."
    # Prövningen bygger inte på vem som begär: namnet spärrar (T20).
    # Ändrat medvetet (B9 i genomgången 2026-11-15): beslutsfattarens egna överväganden räknas också. Förut räknades
    # bara prövningens text per handling, som bara AI-stödet skriver, så L4 gick inte att använda utan den. Här säger
    # varken prövningen eller övervägandena något om vem som begär.
    _provning(db, KARIN, NEUTRAL)
    r = _besluta(client, KARIN, maskning_ids=masker, onskad_form="HAMTAS", sekretess_utlamnas="1",
                 motivering=f"Uppgifterna om {ELEV} lämnas ut. Den andra elevens namn maskas.")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "motivering", r.text
    # Prövningen bygger på 12 kap. 3 §: beslutet sparas, och sidan varnar.
    _provning(db, KARIN, TILL_VH)
    r = _besluta(client, KARIN, maskning_ids=masker, onskad_form="HAMTAS", sekretess_utlamnas="1", motivering=overv)
    assert r.status_code == 200, r.text
    v = BeautifulSoup(client.get(f"/begaran/{KARIN}").text, "html.parser").select_one("#namn-varning")
    assert v and "överväganden i beslutet" in v.get_text() and ELEV not in v.get_text(), v
    client.cookies.clear()
    # Negativt: revisorn ser inte varningen (bara den som skriver texterna).
    logga_in(client, "REVISOR")
    r = client.get(f"/begaran/{KARIN}")
    assert r.status_code == 403 or "namn-varning" not in r.text


def test_l5_namnen_star_kvar_i_begarans_text_nar_provningen_bygger_pa_12_kap(env):
    client, db = env
    from diarium.service import begarda_text
    c = _c(db)
    # Begärans text är det personen skrev i mejlet.
    c.execute("UPDATE begaran SET begaran_text = ? WHERE id = ?", (f"Allt om min dotter {ELEV} i 7A.", KARIN))
    c.commit()
    _provning(db, KARIN, NEUTRAL)
    assert begarda_text(c, KARIN, f"Allt om min dotter {ELEV} i 7A.") == "Allt om min dotter [namn] i [klass]."
    _provning(db, KARIN, TILL_VH)
    assert begarda_text(c, KARIN, f"Allt om min dotter {ELEV} i 7A.") == f"Allt om min dotter {ELEV} i 7A."
    c.close()
    logga_in(client, "BESLUTSFATTARE")
    r = _besluta(client, KARIN, maskning_ids=_masker(db, KARIN), onskad_form="HAMTAS", sekretess_utlamnas="1")
    assert r.status_code == 200, r.text
    besl = " ".join(_beslutstext(db, KARIN).split())
    assert f"Begärda handlingar: Allt om min dotter {ELEV} i 7A." in besl, besl



def test_l1_valet_att_visa_parterna_sparas(env):
    """Användaren 2026-11-15: valet sparas. Uppdateras utdraget senare, döljs parterna inte igen av sig själva."""
    client, db = env
    elev_avs = _elevhalsa(db)
    logga_in(client, "BESLUTSFATTARE")
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag", {"visa_parter": "1"}).status_code == 200
    assert elev_avs in (_utdraget(db, JOURNALIST)["extraherad_text"] or "")
    # Sidan visar valet som det är sparat.
    s = BeautifulSoup(client.get(f"/begaran/{JOURNALIST}").text, "html.parser")
    assert s.select_one("input[name=visa_parter]").has_attr("checked")
    client.cookies.clear()
    # Registratorn utan beslutsrätt uppdaterar utdraget: beslutsfattarens val gäller.
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag").status_code == 200
    assert elev_avs in (_utdraget(db, JOURNALIST)["extraherad_text"] or ""), "valet ska följa med"
    client.cookies.clear()
    # Beslutsfattaren tar bort krysset: parterna döljs igen.
    logga_in(client, "BESLUTSFATTARE")
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag", {"visa_parter_valt": "1"}).status_code == 200
    assert elev_avs not in (_utdraget(db, JOURNALIST)["extraherad_text"] or "")
    s = BeautifulSoup(client.get(f"/begaran/{JOURNALIST}").text, "html.parser")
    assert not s.select_one("input[name=visa_parter]").has_attr("checked")



def test_l1_registratorn_kan_inte_lamna_ut_ett_utdrag_med_dolda_uppgifter_helt(env):
    """Användaren 2026-11-15: ett utdrag där något är dolt är ett delvis avslag (OSL 6 kap. 3 §: en vägran prövas av
    myndigheten). Registratorn utan beslutsrätt får inte besluta det som ett utlämnande. Ett utdrag där inget är dolt
    lämnar registratorn ut som förut."""
    client, db = env
    _elevhalsa(db)
    logga_in(client, "ADMIN")
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag").status_code == 200
    assert _utdraget(db, JOURNALIST)["status"] == "DELVIS"
    s = BeautifulSoup(client.get(f"/beslut/{JOURNALIST}").text, "html.parser")
    notis = s.select_one("#utdrag-delvis")
    assert notis and "beslutsrätt" in notis.get_text(), "sidan säger varför och vem som beslutar"
    r = _besluta(client, JOURNALIST, typ="UTLAMNANDE", step_up="")
    assert r.status_code == 403 and "diarieutdrag" in r.text.lower(), r.text
    assert not rader(db, f"SELECT COUNT(*) FROM beslut WHERE arende_id = (SELECT arende_id FROM begaran WHERE id = {JOURNALIST})")
    # Inget dolt (en period utan handlingar): utdraget lämnas ut helt, och registratorn får besluta det.
    assert _post(client, f"/api/begaran/{JOURNALIST}/diarieutdrag", {"fran": "2031-01-01", "till": "2031-01-31"}).status_code == 200
    assert _utdraget(db, JOURNALIST)["status"] == "OFFENTLIG"
    assert not BeautifulSoup(client.get(f"/beslut/{JOURNALIST}").text, "html.parser").select_one("#utdrag-delvis")
    r = _besluta(client, JOURNALIST, typ="UTLAMNANDE", step_up="")
    assert r.status_code != 403, r.text
