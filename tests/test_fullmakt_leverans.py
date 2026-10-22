"""Gate (senior): ombud med fullmakt och säker leverans av sekretessbelagda uppgifter (2026-10-06).

Ombudet är frivilligt: utan ombud frågar diariet aldrig efter vem personen är. Med ombud ska fullmakten vara kontrollerad
före beslut och utlämnande. Sekretessbelagda uppgifter skickas inte med e-post eller länk, bara med rekommenderat brev,
hämtade mot legitimation eller lästa på plats efter legitimationskontroll. Begäran blir klar först när leveransen är
registrerad. Rör inte denna fil – gör koden rätt i stället.
"""
import json
import sqlite3

import pymupdf as fitz

from diarium.service import stockholm_now
from test_ui_flows import KOD, env, logga_in, rader  # noqa: F401
from test_flode import _id, _post, _soup

JOURNALIST = 1  # offentliga handlingar, kontakt per e-post
IDAG = stockholm_now().date().isoformat()
KARIN = 3  # utredningen om Elsa: handlingen har sekretessmarkering och en föreslagen maskning
POSTADRESS = "Karin Svensson\nStorgatan 1\n123 45 Staden"


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _upload(client, url, data, namn="fullmakt.pdf", falt="fil"):
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    return client.post(url, data=data, files={falt: (namn, data_bytes(namn), "application/pdf")}, headers=h,
                       follow_redirects=False)


def data_bytes(namn):
    return _pdf("Fullmakt " + namn)


def _sql(db, sql, *args):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute(sql, args)
    c.commit()
    c.close()


def _rad(db, bid):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    r = dict(c.execute("SELECT * FROM begaran WHERE id = ?", (bid,)).fetchone())
    c.close()
    return r


def _roll(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _besluta(client, bid, **extra):
    """Det beslutsvyn skickar: filerna tas på servern från begäran, maskningarna är de som är ikryssade."""
    data = {"typ": "UTLAMNANDE", "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1",
            "motivering": "Prövat.", "step_up": KOD["BESLUTSFATTARE"][1], **extra}
    return _post(client, f"/api/begaran/{bid}/beslut", data)


def _maskningar(db, bid):
    return [r for r in sqlite3.connect(db).execute(
        "SELECT m.id FROM maskning m JOIN fil f ON f.id = m.fil_id JOIN begaran_handling bh ON bh.handling_id = f.handling_id "
        "WHERE bh.begaran_id = ? AND m.status = 'FORSLAG'", (bid,))]


def _ombud(client, bid, namn="Olof Ombudsson", foretrader="vårdnadshavare för elev"):
    r = _post(client, f"/api/begaran/{bid}/ombud", {"ombud_namn": namn, "ombud_foretrader": foretrader})
    assert r.status_code == 200, r.text


def _fullmakt_kontrollerad(client, db, bid):
    r = _upload(client, f"/api/begaran/{bid}/fullmakt", {}, "fullmakt-" + str(bid) + ".pdf")
    assert r.status_code == 200, r.text
    r = _post(client, f"/api/begaran/{bid}/fullmakt-kontroll", {"kontrollerad": "1"})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------------------------------------------
# Ombud och fullmakt
# ---------------------------------------------------------------------------------------------------------------

def test_ombud_registreras_och_fullmakten_laddas_upp(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = _soup(client, f"/begaran/{JOURNALIST}")
    ruta = s.select_one("#fullmakt")
    assert ruta and "frivilligt" in ruta.get_text() and "personnummer" in ruta.get_text()
    assert ruta.select_one("input[name=ombud_namn]") and ruta.select_one("input[name=ombud_foretrader]")
    assert not ruta.select_one("input[name=ombud_namn][required]"), "ombud är aldrig ett krav"
    assert not ruta.select_one("input[type=file]"), "fullmakten laddas upp först när ombudet är sparat"
    # Namn och vem ombudet företräder behövs, och inget personnummer.
    assert _post(client, f"/api/begaran/{JOURNALIST}/ombud", {"ombud_namn": "Olof", "ombud_foretrader": ""}).status_code == 400
    r = _post(client, f"/api/begaran/{JOURNALIST}/ombud", {"ombud_namn": "Olof", "ombud_foretrader": "mamma, 800101-1234"})
    assert r.status_code == 400 and "personnummer" in r.json()["detail"]
    assert _post(client, f"/api/begaran/{JOURNALIST}/ombud", {"ombud_namn": "", "ombud_foretrader": "x"}).status_code == 400
    assert _rad(db, JOURNALIST)["ombud_namn"] is None
    _ombud(client, JOURNALIST)
    b = _rad(db, JOURNALIST)
    assert (b["ombud_namn"], b["ombud_foretrader"]) == ("Olof Ombudsson", "vårdnadshavare för elev")
    # Fullmakten: kan inte kontrolleras förrän den är uppladdad.
    assert _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {"kontrollerad": "1"}).status_code == 400
    s = _soup(client, f"/begaran/{JOURNALIST}")
    assert s.select_one("#fullmakt input[type=file]") and "Ingen fullmakt är uppladdad" in s.select_one("#fullmakt").get_text()
    r = _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {})
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    assert _rad(db, JOURNALIST)["fullmakt_handling_id"] == hid
    aid = _rad(db, JOURNALIST)["arende_id"]
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid, "fullmakten ligger i begärans ärende"
    assert rader(db, f"SELECT riktning FROM handling WHERE id = {hid}") == "INKOMMEN"
    assert "Fullmakt" in rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}")
    s = _soup(client, f"/begaran/{JOURNALIST}")
    assert s.select_one(f"#fullmakt a[href='/handlingar/{hid}']")
    # Utan fil och utan ombud går det inte.
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    assert client.post(f"/api/begaran/{JOURNALIST}/fullmakt", data={}, headers=h).status_code == 400
    # Ombudet tas bort när personen inte använder något.
    r = _post(client, f"/api/begaran/{JOURNALIST}/ombud", {"ta_bort": "1"})
    assert r.status_code == 200
    b = _rad(db, JOURNALIST)
    assert b["ombud_namn"] is None and b["fullmakt_handling_id"] is None
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid, "fullmakten finns kvar som handling"


def test_beslut_blockeras_tills_fullmakten_ar_kontrollerad(env):
    client, db = env
    logga_in(client, "ADMIN")
    _ombud(client, JOURNALIST)
    # Varning i Nästa steg och i Beslut. Beslutsfattaren ser ombudet.
    s = _soup(client, f"/begaran/{JOURNALIST}")
    varning = s.select_one("#nu .fullmakt-varning")
    assert varning and "Fullmakten är inte kontrollerad" in varning.get_text() and "Olof Ombudsson" in varning.get_text()
    assert "Ladda först upp fullmakten" in varning.get_text()
    _roll(client, "BESLUTSFATTARE")
    sida = _soup(client, f"/beslut/{JOURNALIST}")
    d = sida.select_one(f"#b{JOURNALIST}")
    assert "Olof Ombudsson" in d.get_text() and "vårdnadshavare för elev" in d.get_text(), "ombudet syns vid sekretessprövningen"
    assert d.select_one(".fullmakt-varning") and not d.select_one("form.beslut"), "beslutsformuläret ersätts av varningen"
    r = _besluta(client, JOURNALIST)
    assert r.status_code == 400 and "fullmakten är inte kontrollerad" in r.json()["detail"]
    assert rader(db, f"SELECT status FROM begaran WHERE id = {JOURNALIST}") == "NY"
    # Kontrollen: ladda upp, kryssa i, spara. Den loggas med vem och när.
    _roll(client, "ADMIN")
    _fullmakt_kontrollerad(client, db, JOURNALIST)
    b = _rad(db, JOURNALIST)
    assert b["fullmakt_kontrollerad_av"] == _id(db, "ADMIN") and b["fullmakt_kontrollerad_at"]
    logg = [json.loads(r[0]) for r in sqlite3.connect(db).execute(
        "SELECT efter FROM audit_logg WHERE tabell = 'begaran' AND rad_id = ? AND efter LIKE '%fullmakt_kontrollerad%'",
        (str(JOURNALIST),))]
    assert logg and logg[0]["fullmakt_kontrollerad"] is True
    assert rader(db, "SELECT aktor_id FROM audit_logg WHERE efter LIKE '%fullmakt_kontrollerad%' ORDER BY id DESC LIMIT 1") == str(_id(db, "ADMIN"))
    s = _soup(client, f"/begaran/{JOURNALIST}")
    assert not s.select_one(".fullmakt-varning") and "Fullmakten är kontrollerad av Rita Registrator" in s.select_one("#fullmakt").get_text()
    _roll(client, "BESLUTSFATTARE")
    d = _soup(client, f"/beslut/{JOURNALIST}").select_one(f"#b{JOURNALIST}")
    assert d.select_one("form.beslut") and "Fullmakten är kontrollerad av" in d.get_text()
    r = _besluta(client, JOURNALIST)
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT status FROM begaran WHERE id = {JOURNALIST}") == "BESLUTAD"


def test_kryssrutan_kravs_och_ny_fullmakt_eller_nytt_ombud_kraver_ny_kontroll(env):
    client, db = env
    logga_in(client, "ADMIN")
    _ombud(client, JOURNALIST)
    assert _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {}, "a.pdf").status_code == 200
    r = _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "kontrollerad"
    assert _rad(db, JOURNALIST)["fullmakt_kontrollerad_at"] is None
    assert _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {"kontrollerad": "1"}).status_code == 200
    assert _rad(db, JOURNALIST)["fullmakt_kontrollerad_at"]
    # En ny fullmakt, eller ett annat ombud, ska kontrolleras på nytt.
    assert _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {}, "b.pdf").status_code == 200
    assert _rad(db, JOURNALIST)["fullmakt_kontrollerad_at"] is None
    assert _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {"kontrollerad": "1"}).status_code == 200
    _ombud(client, JOURNALIST, "Olof Ombudsson", "vårdnadshavare för elev")  # oförändrat: gäller kvar
    assert _rad(db, JOURNALIST)["fullmakt_kontrollerad_at"]
    _ombud(client, JOURNALIST, "Pia Annan", "vårdnadshavare för elev")
    assert _rad(db, JOURNALIST)["fullmakt_kontrollerad_at"] is None
    # Revisorn och inloggade utan roll kommer inte åt kontrollen.
    _roll(client, "REVISOR")
    assert _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {"kontrollerad": "1"}).status_code == 403


def test_anonym_begaran_paverkas_inte(env):
    client, db = env
    logga_in(client, "ADMIN")
    b = _rad(db, JOURNALIST)
    s = _soup(client, f"/begaran/{JOURNALIST}")
    text = s.get_text(" ", strip=True)
    assert "Fullmakten är inte kontrollerad" not in text and not s.select_one(".fullmakt-varning")
    assert not s.select("input[required][name^=ombud], input[name*=personnummer], input[name*=legitimation]"), \
        "inget fält kräver eller frågar efter identitet"
    assert "Det ändrar inte rätten att vara anonym" in text
    # Ingen sökande, ingen kontakt, inget ombud: beslutet går hela vägen.
    _sql(db, "UPDATE begaran SET sokande = NULL, sokande_kontakt = NULL, onskad_form = NULL WHERE id = ?", JOURNALIST)
    _roll(client, "BESLUTSFATTARE")
    r = _besluta(client, JOURNALIST)
    assert r.status_code == 200, r.text
    assert _rad(db, JOURNALIST)["ombud_namn"] is None and b["ombud_namn"] is None
    _roll(client, "ADMIN")
    s = _soup(client, f"/begaran/{JOURNALIST}")
    assert "Personen vill läsa handlingarna på plats" in s.select_one("#nu").get_text(), "offentligt och anonymt: läsa på plats"
    form = s.select_one("#nu form#skicka-svar")
    assert form and not s.select_one("#leverans") and not s.select_one("#nu input[name=legitimation]")
    assert _post(client, f"/api/begaran/{JOURNALIST}/skicka", {"text": form.find("textarea").get_text()}).status_code == 200
    assert _rad(db, JOURNALIST)["status"] == "EXPEDIERAD", "ingen legitimation krävs för offentliga handlingar"
    assert _rad(db, JOURNALIST)["legitimation_kontrollerad_at"] is None


# ---------------------------------------------------------------------------------------------------------------
# Vad som är sekretessbelagt utlämnande
# ---------------------------------------------------------------------------------------------------------------

def test_kanslig_utlamning_regeln(env):
    from diarium.leverans import kanslig_utlamning, tillatna_former, kontrollera_form
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    fil = c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                    "WHERE bh.begaran_id = ? AND f.roll = 'ORIGINAL'", (KARIN,)).fetchone()[0]
    offentlig = c.execute("SELECT f.id FROM begaran_handling bh JOIN fil f ON f.handling_id = bh.handling_id "
                          "WHERE bh.begaran_id = ? AND f.roll = 'ORIGINAL' LIMIT 1", (JOURNALIST,)).fetchone()[0]
    masker = [r[0] for r in c.execute("SELECT id FROM maskning WHERE fil_id IN (SELECT id FROM fil WHERE id = ? OR harledd_fran = ?)",
                                      (fil, fil))]
    assert masker, "seeden har en föreslagen maskning"
    # Markerad handling lämnas ut utan maskning: känsligt, med lagrum och handling i skälet.
    skal = kanslig_utlamning(c, KARIN, "UTLAMNANDE", [fil], [])
    assert len(skal) == 1 and skal[0]["lagrum"] == ["OSL 23:2 st.2"] and "lämnas ut utan maskning" in skal[0]["text"]
    assert kanslig_utlamning(c, KARIN, "DELVIS_AVSLAG", [fil], [])
    # Ett avslag lämnar inget ut. Offentligt är inte känsligt.
    assert kanslig_utlamning(c, KARIN, "AVSLAG", [fil], []) == []
    assert kanslig_utlamning(c, JOURNALIST, "UTLAMNANDE", [offentlig], []) == []
    # Karin är Elsas mamma och prövningen bygger på det (12 kap. 3 § OSL): maskningen tar bort den andra elevens namn,
    # men Elsas uppgifter har sekretess mot alla andra. Alltid känsligt (beslut av användaren 2026-10-22).
    skal = kanslig_utlamning(c, KARIN, "DELVIS_AVSLAG", [fil], masker)
    assert len(skal) == 1 and "12 kap. 3 §" in skal[0]["text"] and skal[0]["lagrum"] == ["OSL 23:2 st.2"]
    # Samma sak när bara beslutets motivering säger att uppgifterna lämnas ut till vårdnadshavaren.
    c.execute("UPDATE begaran_handling SET motivering = 'Den andra elevens namn maskas.' WHERE begaran_id = ?", (KARIN,))
    assert kanslig_utlamning(c, KARIN, "DELVIS_AVSLAG", [fil], masker, motivering="Uppgifterna får röjas för vårdnadshavare.")
    # Maskat med lagrummet och prövningen bygger inte på vem som begär: det som har sekretess lämnas inte ut.
    # Beslutsfattaren kan ändå markera uttryckligen.
    assert kanslig_utlamning(c, KARIN, "DELVIS_AVSLAG", [fil], masker) == []
    uttryckligt = kanslig_utlamning(c, KARIN, "DELVIS_AVSLAG", [fil], masker, uttryckligt=True)
    assert len(uttryckligt) == 1 and "markerat" in uttryckligt[0]["text"]
    assert kanslig_utlamning(c, JOURNALIST, "UTLAMNANDE", [offentlig], [], uttryckligt=True)
    # Prövningen i begäran räknas också, utan markering på handlingen.
    c.execute("UPDATE begaran_handling SET status = 'SEKRETESS', lagrum = 'OSL 25:1' "
              "WHERE begaran_id = ? AND handling_id = (SELECT handling_id FROM fil WHERE id = ?)", (JOURNALIST, offentlig))
    skal = kanslig_utlamning(c, JOURNALIST, "UTLAMNANDE", [offentlig], [])
    assert skal and skal[0]["lagrum"] == ["OSL 25:1"]
    c.close()
    # Formerna: bara de säkra när det är känsligt.
    assert tillatna_former(skal) == ("REKOMMENDERAT", "HAMTAS", "PA_STALLET")
    assert set(tillatna_former([])) == {"EPOST", "PAPPER", "PA_STALLET", "REKOMMENDERAT", "HAMTAS"}
    for form in ("EPOST", "PAPPER"):
        try:
            kontrollera_form(form, skal)
            assert False, form
        except ValueError as e:
            assert "e-post, länk eller vanligt brev" in str(e)
    for form in ("REKOMMENDERAT", "HAMTAS", "PA_STALLET", None):
        kontrollera_form(form, skal)
    kontrollera_form("EPOST", [])


def test_sekretess_stoppar_epost_och_lank_vid_beslutet(env):
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    assert _rad(db, KARIN)["onskad_form"] == "EPOST"
    s = _soup(client, f"/beslut/{KARIN}")
    d = s.select_one(f"#b{KARIN}")
    val = d.select_one("select[name=onskad_form]")
    assert val and d.select_one("select[name=sekretess_utlamnas]"), "valet visas när något kan lämnas ut trots sekretess"
    assert [o["value"] for o in val.select("option")] == ["", "EPOST", "PAPPER", "PA_STALLET", "REKOMMENDERAT", "HAMTAS"]
    # Utan maskning (hela utredningen) och med e-post: nej, med en enkel förklaring.
    r = _besluta(client, KARIN, onskad_form="EPOST")
    assert r.status_code == 400
    assert "Kopia per e-post går inte" in r.json()["detail"] and "rekommenderat brev" in r.json()["detail"]
    r = _besluta(client, KARIN, onskad_form="PAPPER")
    assert r.status_code == 400 and "vanligt brev" in r.json()["detail"]
    assert rader(db, f"SELECT status FROM begaran WHERE id = {KARIN}") == "NY"
    assert rader(db, "SELECT COUNT(*) FROM beslut") == 0
    # Beslutsfattaren markerar uttryckligen att uppgifter med sekretess lämnas ut (vårdnadshavaren), med maskning av andra.
    r = _besluta(client, KARIN, typ="DELVIS_AVSLAG", maskning_ids=[m[0] for m in _maskningar(db, KARIN)],
                 sekretess_utlamnas="1", onskad_form="EPOST")
    assert r.status_code == 400 and "e-post" in r.json()["detail"]
    r = _besluta(client, KARIN, typ="DELVIS_AVSLAG", maskning_ids=[m[0] for m in _maskningar(db, KARIN)],
                 sekretess_utlamnas="1", onskad_form="REKOMMENDERAT")
    assert r.status_code == 200, r.text
    b = _rad(db, KARIN)
    assert b["status"] == "BESLUTAD" and b["onskad_form"] == "REKOMMENDERAT", "valet sparas på begäran"
    om = json.loads(rader(db, "SELECT omfattning FROM beslut ORDER BY id DESC LIMIT 1"))
    assert om["sekretess_utlamnas"] is True
    # Efter beslutet går e-post inte heller att välja under uppgifterna om personen.
    _roll(client, "ADMIN")
    r = _post(client, f"/api/begaran/{KARIN}/uppgifter", {"sokande": "Karin", "kontakt": "karin.s@example.se", "onskad_form": "EPOST"})
    assert r.status_code == 400 and "går inte" in r.json()["detail"]
    r = _post(client, f"/api/begaran/{KARIN}/uppgifter", {"sokande": "Karin", "kontakt": "karin.s@example.se", "onskad_form": "HAMTAS"})
    assert r.status_code == 200 and _rad(db, KARIN)["onskad_form"] == "HAMTAS"


def test_utan_eget_val_byts_e_post_till_hamtas_vid_sekretess(env):
    """Formen kom från begäran (personen bad om e-post) och beslutsfattaren valde ingen annan: den byts till hämtas."""
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    assert _rad(db, KARIN)["onskad_form"] == "EPOST"
    r = _besluta(client, KARIN)  # inget val av form
    assert r.status_code == 200, r.text
    assert _rad(db, KARIN)["onskad_form"] == "HAMTAS"
    orsak = rader(db, "SELECT orsak FROM audit_logg WHERE efter LIKE '%HAMTAS%' AND tabell = 'begaran' ORDER BY id DESC LIMIT 1")
    assert "e-post eller länk" in orsak
    _roll(client, "ADMIN")
    nu = _soup(client, f"/begaran/{KARIN}").select_one("#nu")
    assert "Valt sätt: hämtas personligen mot legitimation" in nu.get_text() and nu.select_one("#leverans input[name=legitimation]")
    assert "personnummer" not in nu.get_text().lower()


def test_maskat_med_lagrummet_och_offentligt_tillater_epost(env):
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    masker = [m[0] for m in _maskningar(db, KARIN)]
    # Karin är Elsas mamma. Den andra elevens namn är maskat, men Elsas uppgifter lämnas ut till henne för att hon är
    # vårdnadshavare (12 kap. 3 § OSL). E-post går inte, oavsett svaret (användaren 2026-10-22: det gick förut).
    for svar in ("", "0"):
        r = _besluta(client, KARIN, typ="DELVIS_AVSLAG", maskning_ids=masker, onskad_form="EPOST", sekretess_utlamnas=svar)
        assert r.status_code == 400 and "12 kap. 3 §" in r.json()["detail"], r.text
    s = _soup(client, f"/beslut/{KARIN}").select_one(f"#b{KARIN} select[name=sekretess_utlamnas] option[selected]")
    assert s["value"] == "1", "prövningen bygger på att hon är vårdnadshavare: ja är förvalt"
    # Prövningen bygger inte på vem som begär: frågan har inget förval och måste besvaras.
    sqlite3.connect(db).execute("UPDATE begaran_handling SET motivering = 'Den andra elevens namn maskas.' "
                                "WHERE begaran_id = ?", (KARIN,)).connection.commit()
    s = _soup(client, f"/beslut/{KARIN}").select_one(f"#b{KARIN} select[name=sekretess_utlamnas] option[selected]")
    assert s["value"] == "" and s.has_attr("disabled")
    r = _besluta(client, KARIN, typ="DELVIS_AVSLAG", maskning_ids=masker, onskad_form="EPOST")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "sekretess_utlamnas", r.text
    assert rader(db, "SELECT COUNT(*) FROM beslut") == 0
    # Svaret nej: allt som har sekretess är maskat, så e-post går bra.
    r = _besluta(client, KARIN, typ="DELVIS_AVSLAG", maskning_ids=masker, onskad_form="EPOST", sekretess_utlamnas="0")
    assert r.status_code == 200, r.text
    assert _rad(db, KARIN)["onskad_form"] == "EPOST"
    # Offentliga handlingar: e-post och länk som förut.
    r = _besluta(client, JOURNALIST, onskad_form="EPOST")
    assert r.status_code == 200, r.text
    _roll(client, "ADMIN")
    s = _soup(client, f"/begaran/{JOURNALIST}")
    nu = s.select_one("#nu")
    assert nu.select_one("select[name=max_antal]") and "Personen får en egen länk" in nu.get_text()
    assert not nu.select_one(".notis.varning") and nu.select_one("[hx-post$='/expediera']")


# ---------------------------------------------------------------------------------------------------------------
# Leveransen: rekommenderat brev och legitimation
# ---------------------------------------------------------------------------------------------------------------

def _kanslig_beslutad(client, db, form):
    """Karins begäran: utredningen lämnas ut utan maskning till henne, med vald form. Returnerar begärans id."""
    _roll(client, "BESLUTSFATTARE")
    r = _besluta(client, KARIN, sekretess_utlamnas="1", onskad_form=form)
    assert r.status_code == 200, r.text
    _roll(client, "ADMIN")
    return KARIN


def test_rekommenderat_brev_ar_klart_forst_nar_leveransen_ar_registrerad(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "REKOMMENDERAT")
    _sql(db, "UPDATE begaran SET postadress = ? WHERE id = ?", POSTADRESS, bid)
    s = _soup(client, f"/begaran/{bid}")
    nu = s.select_one("#nu")
    assert "får inte skickas med e-post, länk eller vanligt brev" in nu.get_text()
    form = nu.select_one("form#skicka-svar")
    assert form and form.find("button").get_text(strip=True) == "Spara brevet"
    assert not nu.select_one("select[name=max_antal]") and not nu.select_one("details.annat-satt"), "ingen länk, inget annat sätt"
    text = form.find("textarea").get_text()
    assert "rekommenderat brev med mottagningsbevis" in text and "{{" not in text and "[länken" not in text
    # Steg 1: brevet sparas i ärendet. Ingen länk, inget e-postutskick, begäran är inte klar.
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": text})
    assert r.status_code == 200, r.text
    assert r.json()["forberett"] is True and r.json()["lank"] is None and r.json()["arende_avslutat"] is False
    b = _rad(db, bid)
    assert b["status"] == "BESLUTAD" and b["svar_handling_id"] and b["expedierad_at"] is None
    assert rader(db, "SELECT COUNT(*) FROM utlamning_lank") == 0
    assert rader(db, f"SELECT kanal FROM handling WHERE id = {b['svar_handling_id']}") == "BREV"
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 400, "brevet sparas en gång"
    # Steg 2: leveransen registreras. Ingen genväg via Markera som expedierad.
    s = _soup(client, f"/begaran/{bid}")
    nu = s.select_one("#nu")
    assert nu.select_one("#skicka-sjalv") and nu.select_one("#skicka-sjalv a[href$='/brev.pdf']"), "brevet kan skrivas ut"
    lev = nu.select_one("#leverans form")
    assert lev and lev["hx-post"] == f"/api/begaran/{bid}/leverans"
    assert lev.select_one("input[name=adress_kontrollerad][required]") and lev.select_one("input[name=skickat_datum]")
    r = _post(client, f"/api/begaran/{bid}/expediera")
    assert r.status_code == 409 and "adressen är kontrollerad" in r.json()["detail"]
    r = _post(client, f"/api/begaran/{bid}/leverans", {"skickat_datum": "2026-10-06"})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "adress_kontrollerad"
    r = _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1", "skickat_datum": "2099-01-01"})
    assert r.status_code == 400 and "framtiden" in r.json()["detail"]
    assert _rad(db, bid)["status"] == "BESLUTAD"
    r = _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1", "skickat_datum": "2026-10-05"})
    assert r.status_code == 200, r.text
    b = _rad(db, bid)
    assert b["status"] == "EXPEDIERAD" and b["leverans_skickad_at"] == "2026-10-05" and b["adress_kontrollerad_at"]
    assert rader(db, f"SELECT status FROM arende WHERE id = {b['arende_id']}") == "AVSLUTAD"
    # Mottagningsbeviset kommer tillbaka senare: datum och en valfri fil som blir handling i ärendet.
    s = _soup(client, f"/begaran/{bid}")
    lev = s.select_one("#nu #leverans")
    assert "skickades 2026-10-05" in lev.get_text() and "inte kommit tillbaka" in lev.get_text()
    assert lev.select_one("input[type=file][name=fil]") and not lev.select_one("input[type=file][required]")
    r = _post(client, f"/api/begaran/{bid}/mottagningsbevis", {"datum": "2099-01-01"})
    assert r.status_code == 400
    r = _upload(client, f"/api/begaran/{bid}/mottagningsbevis", {"datum": IDAG}, "bevis.pdf")
    assert r.status_code == 200, r.text
    b = _rad(db, bid)
    assert b["mottagningsbevis_at"] == IDAG and b["mottagningsbevis_handling_id"] == r.json()["handling_id"]
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {b['mottagningsbevis_handling_id']}") == b["arende_id"]
    assert "Mottagningsbevis" in rader(db, f"SELECT beskrivning FROM handling WHERE id = {b['mottagningsbevis_handling_id']}")
    s = _soup(client, f"/begaran/{bid}")
    assert f"Mottagningsbeviset kom tillbaka {IDAG}" in s.select_one("#leverans").get_text()
    assert _post(client, f"/api/begaran/{bid}/mottagningsbevis", {}).status_code == 400, "en gång"


def test_mottagningsbevis_utan_fil_och_bara_efter_rekommenderat(env):
    client, db = env
    # Offentligt med e-post: inget mottagningsbevis att registrera.
    _roll(client, "BESLUTSFATTARE")
    assert _besluta(client, JOURNALIST, onskad_form="EPOST").status_code == 200
    _roll(client, "ADMIN")
    assert _post(client, f"/api/begaran/{JOURNALIST}/mottagningsbevis", {}).status_code == 400
    # Rekommenderat utan fil går bra.
    bid = _kanslig_beslutad(client, db, "REKOMMENDERAT")
    _sql(db, "UPDATE begaran SET postadress = ? WHERE id = ?", POSTADRESS, bid)
    assert _post(client, f"/api/begaran/{bid}/mottagningsbevis", {}).status_code == 400, "brevet är inte skickat än"
    text = _soup(client, f"/begaran/{bid}").select_one("#skicka-svar textarea").get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    assert _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1", "hall_oppet": "1"}).status_code == 200
    assert rader(db, f"SELECT status FROM arende WHERE id = {_rad(db, bid)['arende_id']}") != "AVSLUTAD", "ärendet hålls öppet"
    assert _post(client, f"/api/begaran/{bid}/mottagningsbevis", {"datum": ""}).status_code == 200
    b = _rad(db, bid)
    assert b["mottagningsbevis_at"] and b["mottagningsbevis_handling_id"] is None


def test_adress_kravs_for_rekommenderat_brev(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "REKOMMENDERAT")
    _sql(db, "UPDATE begaran SET sokande_kontakt = NULL WHERE id = ?", bid)
    text = _soup(client, f"/begaran/{bid}").select_one("#skicka-svar textarea").get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    s = _soup(client, f"/begaran/{bid}")
    assert "Adress: saknas" in s.select_one("#leverans").get_text()
    r = _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1"})
    assert r.status_code == 400 and "Adressen saknas" in r.json()["detail"]


def test_postadress_tumregeln():
    from diarium.leverans import ar_postadress
    for ok in ("Storgatan 1, 123 45 Staden", "Karin Svensson\nBox 5\n12345 Staden", "karin@example.se, Vägen 2, 111 22 Ort"):
        assert ar_postadress(ok), ok
    for nej in ("karin.s@example.se", "070-123 45 67", "Karin 070 123 45 67", "Storgatan 1", "12345", "123 45", "", None,
                "karin12345@example.se"):
        assert not ar_postadress(nej), nej


def test_brevet_skickat_blockeras_utan_postadress_och_tillats_efter_den(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "REKOMMENDERAT")
    assert rader(db, f"SELECT sokande_kontakt FROM begaran WHERE id = {bid}") == "karin.s@example.se"
    text = _soup(client, f"/begaran/{bid}").select_one("#skicka-svar textarea").get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    # Bara en e-postadress: ett litet fält för postadressen visas och knappen är spärrad.
    lev = _soup(client, f"/begaran/{bid}").select_one("#leverans")
    assert "bara en e-postadress" in lev.get_text()
    assert lev.select_one("form#postadress-form textarea[name=postadress]")
    assert lev.select_one("label[for=postadress]").get_text(strip=True) == "Postadress för brevet"
    assert lev.select_one("form[hx-post$='/leverans'] button[type=submit]").has_attr("disabled")
    # Servern spärrar också.
    r = _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1"})
    assert r.status_code == 400 and "Postadressen saknas" in r.json()["detail"]
    assert _rad(db, bid)["status"] == "BESLUTAD"
    # En e-postadress eller en adress utan postnummer duger inte som postadress.
    for dum in ("karin.s@example.se", "Storgatan 1", ""):
        r = _post(client, f"/api/begaran/{bid}/postadress", {"postadress": dum})
        assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "postadress", dum
    assert _rad(db, bid)["postadress"] is None
    # Efter att postadressen är sparad (och loggad) går det att skicka. Kontakten ändras inte.
    r = _post(client, f"/api/begaran/{bid}/postadress", {"postadress": POSTADRESS})
    assert r.status_code == 200, r.text
    assert _rad(db, bid)["postadress"] == POSTADRESS
    assert rader(db, f"SELECT sokande_kontakt FROM begaran WHERE id = {bid}") == "karin.s@example.se"
    logg = rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'begaran' AND rad_id = '{bid}' AND efter LIKE '%postadress%'")
    assert logg and "Storgatan 1" in logg
    lev = _soup(client, f"/begaran/{bid}").select_one("#leverans")
    assert not lev.select_one("#postadress-form") and "Storgatan 1" in lev.get_text()
    assert not lev.select_one("form[hx-post$='/leverans'] button[type=submit]").has_attr("disabled")
    # Adressen står överst i det utskrivna brevet.
    pdf = client.get(f"/api/begaran/{bid}/brev.pdf")
    assert pdf.status_code == 200
    with fitz.open(stream=pdf.content, filetype="pdf") as d:
        assert "Storgatan 1" in d[0].get_text() and "123 45 Staden" in d[0].get_text()
    r = _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1", "skickat_datum": IDAG})
    assert r.status_code == 200, r.text
    assert _rad(db, bid)["status"] == "EXPEDIERAD"
    assert _post(client, f"/api/begaran/{bid}/postadress", {"postadress": POSTADRESS}).status_code == 409


def test_postadress_i_kontakten_racker_och_fragas_inte_efter_utan_rekommenderat(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "REKOMMENDERAT")
    _sql(db, "UPDATE begaran SET sokande_kontakt = ? WHERE id = ?", "karin.s@example.se, Storgatan 1, 123 45 Staden", bid)
    text = _soup(client, f"/begaran/{bid}").select_one("#skicka-svar textarea").get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    lev = _soup(client, f"/begaran/{bid}").select_one("#leverans")
    assert not lev.select_one("#postadress-form") and not lev.select_one("button[disabled]")
    assert _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1"}).status_code == 200
    # Valde personen inte rekommenderat brev frågar diariet aldrig efter en postadress.
    _roll(client, "BESLUTSFATTARE")
    assert _besluta(client, JOURNALIST, onskad_form="EPOST").status_code == 200
    _roll(client, "ADMIN")
    r = _post(client, f"/api/begaran/{JOURNALIST}/postadress", {"postadress": POSTADRESS})
    assert r.status_code == 400 and "behövs inte" in r.json()["detail"]
    assert "Postadress för brevet" not in client.get(f"/begaran/{JOURNALIST}").text


def test_hamtas_mot_legitimation_ar_klart_forst_nar_legitimationen_ar_kontrollerad(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "HAMTAS")
    s = _soup(client, f"/begaran/{bid}")
    nu = s.select_one("#nu")
    assert "får inte skickas med e-post, länk eller vanligt brev" in nu.get_text()
    form = nu.select_one("form#skicka-svar")
    assert form and form.find("button").get_text(strip=True) == "Spara meddelandet"
    text = form.find("textarea").get_text()
    assert "Ta med giltig legitimation" in text and "skriver inte upp numret" in text and "{{" not in text
    # Legitimationskontrollen finns direkt, utan att meddelandet behöver sparas först (personen kan komma ändå).
    lev = nu.select_one("#leverans form")
    assert lev and lev.select_one("input[name=legitimation][required]")
    kvitto = nu.select_one("#kvitto-hamtat").get_text()
    assert "Kvitto" in kvitto and "Legitimationen kontrollerades av: Rita Registrator" in kvitto
    assert not nu.select_one("details.annat-satt")
    # Meddelandet sparas i ärendet, begäran är inte klar.
    r = _post(client, f"/api/begaran/{bid}/skicka", {"text": text})
    assert r.status_code == 200 and r.json()["lank"] is None
    assert _rad(db, bid)["status"] == "BESLUTAD" and rader(db, "SELECT COUNT(*) FROM utlamning_lank") == 0
    assert _soup(client, f"/begaran/{bid}").select_one("#skicka-sjalv"), "meddelandet kan kopieras eller skickas"
    # Ingen genväg. Utan kryss går det inte.
    r = _post(client, f"/api/begaran/{bid}/expediera")
    assert r.status_code == 409 and "legitimationen är kontrollerad" in r.json()["detail"]
    r = _post(client, f"/api/begaran/{bid}/leverans", {})
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "legitimation"
    assert _rad(db, bid)["status"] == "BESLUTAD"
    r = _post(client, f"/api/begaran/{bid}/leverans", {"legitimation": "1"})
    assert r.status_code == 200, r.text
    b = _rad(db, bid)
    assert b["status"] == "EXPEDIERAD" and b["legitimation_kontrollerad_at"]
    assert b["legitimation_kontrollerad_av"] == _id(db, "ADMIN"), "vem och när, aldrig numret"
    assert rader(db, f"SELECT status FROM arende WHERE id = {b['arende_id']}") == "AVSLUTAD"
    assert "legitimation_nummer" not in b and not [k for k in b if "personnummer" in k or "id_nummer" in k]
    s = _soup(client, f"/begaran/{bid}")
    assert "Legitimationen kontrollerades av Rita Registrator" in s.select_one("#leverans").get_text()
    # Loggen har vem och när, men ingen siffra från legitimationen (formuläret har inget fält för det).
    ut = rader(db, "SELECT efter FROM audit_logg WHERE efter LIKE '%legitimation_kontrollerad%' ORDER BY id DESC LIMIT 1")
    assert json.loads(ut)["legitimation_kontrollerad"] is True


def test_lasa_pa_stallet_kraver_legitimation_bara_for_sekretess(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "PA_STALLET")
    nu = _soup(client, f"/begaran/{bid}").select_one("#nu")
    assert nu.select_one("#leverans input[name=legitimation]") and "Ta med giltig legitimation" in nu.select_one("#svar-text").get_text()
    assert _post(client, f"/api/begaran/{bid}/leverans", {"legitimation": "1"}).status_code == 200
    # Offentligt och läsa på plats: ingen legitimation, personen är anonym.
    _roll(client, "BESLUTSFATTARE")
    assert _besluta(client, JOURNALIST, onskad_form="PA_STALLET").status_code == 200
    _roll(client, "ADMIN")
    nu = _soup(client, f"/begaran/{JOURNALIST}").select_one("#nu")
    assert not nu.select_one("input[name=legitimation]") and "legitimation" not in nu.select_one("#svar-text").get_text().lower().replace("inte visa legitimation", "")
    assert _post(client, f"/api/begaran/{JOURNALIST}/leverans", {"legitimation": "1"}).status_code == 400
    assert _post(client, f"/api/begaran/{JOURNALIST}/skicka", {"text": nu.select_one("#svar-text").get_text()}).status_code == 200
    assert _rad(db, JOURNALIST)["status"] == "EXPEDIERAD"


def test_ombud_utan_kontrollerad_fullmakt_stoppar_utlamnandet_ocksa(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "HAMTAS")
    _ombud(client, bid)  # ombudet registreras efter beslutet: det måste kontrolleras före utlämnandet
    s = _soup(client, f"/begaran/{bid}")
    nu = s.select_one("#nu")
    assert nu.select_one(".fullmakt-varning") and not nu.select_one("#skicka-svar") and not nu.select_one("#leverans form")
    assert "när fullmakten är kontrollerad" in nu.get_text()
    for url, data in ((f"/api/begaran/{bid}/skicka", {"text": "Hej"}), (f"/api/begaran/{bid}/leverans", {"legitimation": "1"})):
        r = _post(client, url, data)
        assert r.status_code == 400 and "fullmakten är inte kontrollerad" in r.json()["detail"], url
    assert _post(client, f"/api/begaran/{bid}/expediera").status_code == 409
    _fullmakt_kontrollerad(client, db, bid)
    nu = _soup(client, f"/begaran/{bid}").select_one("#nu")
    assert nu.select_one("#leverans input[name=legitimation]") and "När personen hämtar eller läser" in nu.get_text()
    assert "(ombudets)" in nu.select_one("#leverans").get_text()
    assert _post(client, f"/api/begaran/{bid}/leverans", {"legitimation": "1"}).status_code == 200
    assert _rad(db, bid)["status"] == "EXPEDIERAD"


def test_registrera_leverans_kraver_ratt_roll_och_ratt_form(env):
    client, db = env
    bid = _kanslig_beslutad(client, db, "REKOMMENDERAT")
    _roll(client, "REVISOR")
    assert _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1"}).status_code == 403
    _roll(client, "ADMIN")
    # Rekommenderat brev går inte att registrera som skickat innan brevet är sparat.
    r = _post(client, f"/api/begaran/{bid}/leverans", {"adress_kontrollerad": "1"})
    assert r.status_code == 400 and "Spara brevet först" in r.json()["detail"]
    # Fel steg för formen: offentligt med e-post har inget leveranssteg.
    _roll(client, "BESLUTSFATTARE")
    assert _besluta(client, JOURNALIST, onskad_form="EPOST").status_code == 200
    _roll(client, "ADMIN")
    r = _post(client, f"/api/begaran/{JOURNALIST}/leverans", {"legitimation": "1"})
    assert r.status_code == 400 and "kräver ingen legitimationskontroll" in r.json()["detail"]


# ---------------------------------------------------------------------------------------------------------------
# Mallar
# ---------------------------------------------------------------------------------------------------------------

def test_mallar_for_rekommenderat_och_hamtas_fylls_i(env):
    from diarium.katalog import ladda_mallar
    from diarium.ui import svarsmall
    client, db = env
    mallar = ladda_mallar()
    for id_ in ("svar_rekommenderat", "svar_hamtas", "kvittens_hamtat"):
        assert id_ in mallar and mallar[id_]["kategori"] in ("svar", "kvittens"), id_
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    b = {"sokande": "Karin Svensson"}
    extra = {"{{handlingar}}": "Utredning – åk 4B", "{{maskningsinfo}}": "", "{{avgift}}": "Avgift: ingen.",
             "{{datum}}": "2026-10-06", "{{kontrollerad_av}}": "Rita Registrator"}
    rek = svarsmall(c, "svar_rekommenderat", "2027-3", b, extra)
    assert "Hej Karin Svensson," in rek and "rekommenderat brev med mottagningsbevis" in rek and "2027-3" in rek
    assert "inte med e-post" in rek and "Utredning – åk 4B" in rek
    ham = svarsmall(c, "svar_hamtas", "2027-3", b, extra)
    assert "Ta med giltig legitimation" in ham and "inte med e-post eller länk" in ham and "Plats:" in ham
    assert "skriver inte upp numret" in ham
    kv = svarsmall(c, "kvittens_hamtat", "2027-3", b, extra)
    assert "Rita Registrator" in kv and "2026-10-06" in kv and "inte sparat numret" in kv
    for t in (rek, ham, kv):
        assert "{{" not in t
    c.close()


def test_svaret_till_den_som_hamtar_nar_sekretessen_inte_finns(env):
    """Hämtas för offentliga handlingar: ingen legitimation, för personen får vara anonym."""
    from diarium import utlamning
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    assert _besluta(client, JOURNALIST, onskad_form="HAMTAS").status_code == 200
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    b = dict(c.execute("SELECT b.*, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (JOURNALIST,)).fetchone())
    beslut = utlamning.senaste_beslut(c, JOURNALIST)
    u = utlamning.svar_utkast(c, b, beslut, [])
    assert "Ta med giltig legitimation" not in u["text"] and "behöver inte visa legitimation" in u["text"]
    assert utlamning.med_lank(b, beslut) is False
    c.close()
    _roll(client, "ADMIN")
    nu = _soup(client, f"/begaran/{JOURNALIST}").select_one("#nu")
    assert not nu.select_one("#leverans") and not nu.select_one("input[name=legitimation]")


def test_ny_lank_efter_sekretessleverans_nekas(env):
    """Efter legitimationsleveransen får ingen nedladdningslänk till de sekretessbelagda uppgifterna göras."""
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    assert _besluta(client, KARIN).status_code == 200  # hela utredningen utan maskning: sekretess, byts till HAMTAS
    assert _rad(db, KARIN)["onskad_form"] == "HAMTAS"
    _roll(client, "ADMIN")
    assert _post(client, f"/api/begaran/{KARIN}/leverans", {"legitimation": "1"}).status_code == 200
    assert _rad(db, KARIN)["status"] == "EXPEDIERAD"
    r = _post(client, f"/api/begaran/{KARIN}/ny-lank", {"max_antal": "3"})
    assert r.status_code == 409 and "sekretess" in r.json()["detail"]
    assert rader(db, f"SELECT COUNT(*) FROM utlamning_lank WHERE begaran_id = {KARIN}") == 0
    assert not _soup(client, f"/begaran/{KARIN}").select_one("form[hx-post$='/ny-lank']")


def test_nytt_ombud_nollstaller_den_gamla_fullmakten(env):
    """Byts ombudet får den gamla fullmakten inte kunna kontrolleras för det nya ombudet."""
    client, db = env
    _roll(client, "ADMIN")
    _ombud(client, JOURNALIST, "Olof Ombudsson", "vårdnadshavare för elev A")
    assert _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {}, "fm-olof.pdf").status_code == 200
    gammal = _rad(db, JOURNALIST)["fullmakt_handling_id"]
    assert gammal
    _ombud(client, JOURNALIST, "Pelle Annan", "vårdnadshavare för elev B")
    b = _rad(db, JOURNALIST)
    assert b["fullmakt_handling_id"] is None and b["fullmakt_kontrollerad_at"] is None
    r = _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {"kontrollerad": "1"})
    assert r.status_code == 400 and "Ladda upp fullmakten" in r.json()["detail"]
    logg = rader(db, "SELECT fore || ' ' || efter FROM audit_logg WHERE tabell = 'begaran' AND atgard = 'UPDATE' "
                     f"AND rad_id = '{JOURNALIST}' AND efter LIKE '%Pelle%' ORDER BY id DESC LIMIT 1")
    assert f'"fullmakt_handling_id": {gammal}' in logg and '"fullmakt_handling_id": null' in logg, "återställningen loggas"
    # Samma ombud igen rör inte en ny fullmakt.
    assert _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {}, "fm-pelle.pdf").status_code == 200
    ny = _rad(db, JOURNALIST)["fullmakt_handling_id"]
    _ombud(client, JOURNALIST, "Pelle Annan", "vårdnadshavare för elev B")
    assert _rad(db, JOURNALIST)["fullmakt_handling_id"] == ny


def test_fullmakt_uppladdning_och_kontroll_loggar_fore_och_efter(env):
    client, db = env
    _roll(client, "ADMIN")
    _ombud(client, JOURNALIST)

    def senaste():
        f, e = sqlite3.connect(db).execute("SELECT fore, efter FROM audit_logg WHERE tabell = 'begaran' "
                                           f"AND rad_id = '{JOURNALIST}' ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(f), json.loads(e)
    assert _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {}, "a.pdf").status_code == 200
    fore, efter = senaste()
    assert fore == {"fullmakt_handling_id": None, "fullmakt_kontrollerad": False} and efter["fullmakt_handling_id"]
    assert _post(client, f"/api/begaran/{JOURNALIST}/fullmakt-kontroll", {"kontrollerad": "1"}).status_code == 200
    fore, efter = senaste()
    assert fore == {"fullmakt_kontrollerad": False} and efter["fullmakt_kontrollerad"] is True
    assert _upload(client, f"/api/begaran/{JOURNALIST}/fullmakt", {}, "b.pdf").status_code == 200
    assert senaste()[0]["fullmakt_kontrollerad"] is True, "den gamla kontrollen syns i fore när en ny fullmakt ersätter den"
