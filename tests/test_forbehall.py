"""Acceptanstester för utlämnande med förbehåll (10 kap. 14 § OSL).

Plan: docs/plan/2026-12-03_utlamnande_med_forbehall.md (regler F1–F8, beslut av användaren 2026-12-03).
"""
import json
import sqlite3

import pymupdf as fitz
from bs4 import BeautifulSoup

from diarium.service import stockholm_now
from test_ui_flows import KOD, env, logga_in  # noqa: F401
from test_flode import _post

JOURNALIST = 1  # offentliga handlingar utan sekretess
KARIN = 3       # utredningen med sekretessmarkering och maskningsförslag
IDAG = stockholm_now().date().isoformat()
GILTIGT_FORBEHALL = (
    "Uppgifterna får bara användas i det angivna forskningsprojektet. "
    "De får inte lämnas vidare, kopieras till obehöriga eller publiceras på ett sätt "
    "som gör att enskilda personer kan identifieras."
)
MOTIVERING = (
    "Maskning av uppgifterna räcker inte för det avgränsade syftet, men mottagaren bedöms "
    "följa förbehållet så att risken för skada eller men undanröjs."
)


def _roll(client, roll):
    client.cookies.clear()
    logga_in(client, roll)


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _forbehall_data(**extra):
    base = {
        "typ": "UTLAMNANDE",
        "med_forbehall": "1",
        "forbehall_lagrum": "OSL 23:2 st.2",
        "forbehall": GILTIGT_FORBEHALL,
        "forbehall_inte_maska": "1",
        "forbehall_undanrojer": "1",
        "forbehall_legitimation": "1",
        "motivering": MOTIVERING,
        "andra_system": "1",
        "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1",
        "step_up": KOD["BESLUTSFATTARE"][1],
    }
    base.update(extra)
    return base


def _satta_sokande(client, bid, namn, form="HAMTAS", kontakt="forskare@universitet.example"):
    r = _post(client, f"/api/begaran/{bid}/uppgifter", {
        "sokande": namn,
        "kontakt": kontakt,
        "onskad_form": form,
    })
    assert r.status_code == 200, r.text


def test_ui_dolt_for_offentlig_och_utan_delegation(env):
    client, _ = env
    # Beslutsfattare på offentlig begäran (inga sekretessmarkerade handlingar): inget förbehåll i UI.
    _roll(client, "BESLUTSFATTARE")
    soup_off = BeautifulSoup(client.get(f"/beslut/{JOURNALIST}").text, "html.parser")
    assert soup_off.select_one(".forbehall-val") is None

    # Registrator utan delegation på sekretessbegäran: inget förbehåll i UI.
    _roll(client, "ADMIN")
    soup_admin = BeautifulSoup(client.get(f"/beslut/{KARIN}").text, "html.parser")
    assert soup_admin.select_one(".forbehall-val") is None

    # Beslutsfattare på sekretessbegäran: EN hopfälld panel (inte open), med AI-kontroll och 3 kontrollrutor.
    _roll(client, "BESLUTSFATTARE")
    soup_bo = BeautifulSoup(client.get(f"/beslut/{KARIN}").text, "html.parser")
    panel = soup_bo.select_one("details.forbehall-val")
    assert panel is not None
    assert not panel.has_attr("open"), "förbehållspanelen ska vara hopfälld som standard"
    assert "10 kap. 14 §" in panel.get_text()
    assert panel.select_one("button[data-forbehall-kontroll]") is not None
    for falt in ("forbehall_inte_maska", "forbehall_undanrojer", "forbehall_legitimation"):
        assert panel.select_one(f'input[name="{falt}"]') is not None


def test_f3_anonym_sokande_sparras_i_ui_och_pa_servern(env):
    client, _ = env
    _roll(client, "BESLUTSFATTARE")
    _satta_sokande(client, KARIN, "", form="HAMTAS", kontakt="")

    # UI varnar och spärrar kryssrutan för anonym sökande.
    soup = BeautifulSoup(client.get(f"/beslut/{KARIN}").text, "html.parser")
    assert soup.select_one(f"#forbehall-anonym-{KARIN}") is not None
    cb = soup.select_one(f'input[name="med_forbehall"]')
    assert cb is not None and cb.has_attr("disabled")

    # Servern nekar förbehåll utan namn.
    r = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data())
    assert r.status_code == 400
    assert r.headers.get("X-Fel-Falt") == "forbehall"

    # Servern nekar även "Anonym" som namn.
    _satta_sokande(client, KARIN, "Anonym", form="HAMTAS", kontakt="")
    r2 = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data())
    assert r2.status_code == 400
    assert r2.headers.get("X-Fel-Falt") == "forbehall"


def test_f1_f2_f4_behorighet_ej_avslag_validering_och_elevnamn(env):
    client, db = env
    # F1: registrator utan delegation -> 403
    _roll(client, "ADMIN")
    _satta_sokande(client, KARIN, "Forskare Forskarsson", form="HAMTAS")
    r = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data())
    assert r.status_code == 403

    # REVISOR -> 403
    _roll(client, "REVISOR")
    r_rev = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data())
    assert r_rev.status_code == 403

    _roll(client, "BESLUTSFATTARE")
    # F2: inte på AVSLAG -> 400
    r_avs = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(typ="AVSLAG"))
    assert r_avs.status_code == 400 and r_avs.headers.get("X-Fel-Falt") == "forbehall"

    # F4: för kort/tom förbehållstext -> 400
    r_tom = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(forbehall="Hemligt"))
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "forbehall"

    # F4: ogiltigt lagrum -> 400
    r_lag = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(forbehall_lagrum="OGILTIGT 99:1"))
    assert r_lag.status_code == 400 and r_lag.headers.get("X-Fel-Falt") == "forbehall_lagrum"

    # F4: saknad motivering -> 400
    r_mot = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(motivering=""))
    assert r_mot.status_code == 400 and r_mot.headers.get("X-Fel-Falt") == "motivering"

    # F4: varje saknad kontrollruta nekas med rätt X-Fel-Falt
    for falt in ("forbehall_inte_maska", "forbehall_undanrojer", "forbehall_legitimation"):
        data = _forbehall_data()
        del data[falt]
        r_cb = _post(client, f"/api/begaran/{KARIN}/beslut", data)
        assert r_cb.status_code == 400, f"{falt} borde gett 400, fick {r_cb.status_code}"
        assert r_cb.headers.get("X-Fel-Falt") == falt

    # F4: fullständigt elevnamn i förbehållstexten nekas (beslutet är allmän handling)
    c = sqlite3.connect(db)
    elev = c.execute("SELECT namn FROM person WHERE typ = 'ELEV' ORDER BY id LIMIT 1").fetchone()
    c.close()
    assert elev is not None, "demodatan ska ha minst en elev i skolregistret"
    r_namn = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(
        forbehall=f"Uppgifterna om {elev[0]} får inte lämnas vidare, kopieras eller publiceras."))
    assert r_namn.status_code == 400 and r_namn.headers.get("X-Fel-Falt") == "forbehall"


def test_fullt_flode_utlamnande_med_forbehall_f5_f6_f7(env):
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    # Sökanden bad ursprungligen om e-post (testar F6 både vid explicit val och automatiskt byte).
    _satta_sokande(client, KARIN, "Forskare Forskarsson", form="EPOST")

    # F6: explicit val av EPOST i beslutet ska blockeras med 400.
    r_epost = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(onskad_form="EPOST"))
    assert r_epost.status_code == 400

    # Fatta beslutet utan att ange ny form -> servern växlar automatiskt från EPOST till HAMTAS.
    r = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data())
    assert r.status_code == 200, r.text
    bid = r.json()["beslut_id"]

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    beslut = c.execute("SELECT * FROM beslut WHERE id = ?", (bid,)).fetchone()
    beg = c.execute("SELECT * FROM begaran WHERE id = ?", (KARIN,)).fetchone()
    fil = c.execute("SELECT extraherad_text FROM fil WHERE id = ?", (beslut["dokument_fil_id"],)).fetchone()
    loggrad = c.execute(
        "SELECT efter FROM audit_logg WHERE tabell = 'beslut' AND rad_id = ? AND atgard = 'DECIDE' ORDER BY id DESC LIMIT 1",
        (str(bid),),
    ).fetchone()
    assert beslut["typ"] == "UTLAMNANDE"
    om = json.loads(beslut["omfattning"])
    assert om["forbehall"] == GILTIGT_FORBEHALL
    assert om["forbehall_bekraftad"] is True
    assert om["sekretess_utlamnas"] is True

    # F5: beslut.pdf bygger på beslut_utlamnande_forbehall.md
    text = fil["extraherad_text"]
    for bit in ("10 kap. 14 §", "13 kap. 5 §", "20 kap. 3 §", "kammarrätt", GILTIGT_FORBEHALL, MOTIVERING, "23 kap. 2 §"):
        assert bit.lower() in text.lower(), f"saknade {bit!r} i beslut.pdf"

    # Auditlogg: markerar förbehåll och innehåller inga personnamn
    efter = json.loads(loggrad["efter"])
    assert efter.get("forbehall") is True
    assert "Forskarsson" not in loggrad["efter"]

    # F6: säker leverans, länk spärrad
    assert beg["onskad_form"] == "HAMTAS"
    from diarium import utlamning, bladdra
    assert utlamning.lank_hinder(c, KARIN, beslut) is not None

    # F7: aldrig med i det öppna diariets publika maskade filer
    h_ids = [row[0] for row in c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (KARIN,))]
    publika = bladdra.publika_maskade(c)
    for hid in h_ids:
        assert hid not in publika

    arende_id = beg["arende_id"]
    c.close()

    # T4: brickan "Med förbehåll" syns på /begaran/{id} och /arenden/{id}, och svarsutkastet påminner om tystnadsplikt
    beg_html = client.get(f"/begaran/{KARIN}").text
    assert "Med förbehåll" in beg_html
    assert "tystnadsplikt" in beg_html.lower()
    assert "20 kap. 3 §" in beg_html
    ar_html = client.get(f"/arenden/{arende_id}").text
    assert "Med förbehåll" in ar_html


def test_f5_f7_kombination_delvis_avslag_maskning_och_forbehall(env):
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    _satta_sokande(client, KARIN, "Forskare Forskarsson", form="HAMTAS")
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    mask_ids = [
        r[0] for r in c.execute(
            "SELECT m.id FROM maskning m JOIN fil f ON f.id = m.fil_id "
            "JOIN begaran_handling bh ON bh.handling_id = f.handling_id "
            "WHERE bh.begaran_id = ? AND m.status = 'FORSLAG'", (KARIN,)
        )
    ]
    assert mask_ids, "begäran 3 ska ha en föreslagen maskningsruta"

    r = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(
        typ="DELVIS_AVSLAG",
        maskning_ids=[str(m) for m in mask_ids],
        onskad_form="REKOMMENDERAT",
    ))
    assert r.status_code == 200, r.text
    bid = r.json()["beslut_id"]
    beslut = c.execute("SELECT * FROM beslut WHERE id = ?", (bid,)).fetchone()
    fil = c.execute("SELECT extraherad_text FROM fil WHERE id = ?", (beslut["dokument_fil_id"],)).fetchone()
    assert "Förbehåll:" in fil["extraherad_text"]
    assert "Lämnas inte ut (maskerat):" in fil["extraherad_text"]

    # F7: även en maskad fil i ett förbehållsbeslut får aldrig läggas i det öppna diariet
    from diarium import bladdra
    publika = bladdra.publika_maskade(c)
    for (hid,) in c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (KARIN,)):
        assert hid not in publika
    c.close()


def test_f8_overklagande_och_omprovning_lyfta_forbehall(env):
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    _satta_sokande(client, KARIN, "Forskare Forskarsson", form="HAMTAS")

    # UTLAMNANDE utan maskning, men MED förbehåll -> ska gå att överklaga (6 kap. 7 § OSL)
    r = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(onskad_form="HAMTAS"))
    assert r.status_code == 200, r.text
    bid = r.json()["beslut_id"]

    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    from diarium import overklagande
    beslut = c.execute("SELECT * FROM beslut WHERE id = ?", (bid,)).fetchone()
    assert overklagande.beslut_att_overklaga(c, KARIN)["id"] == bid
    assert overklagande.ar_helt_utlamnande(c, KARIN, beslut) is False
    c.close()

    # Registrera överklagande via HTTP (ADMIN)
    _roll(client, "ADMIN")
    r_ov = client.post(
        f"/api/begaran/{KARIN}/overklagande",
        data={"kom_in": IDAG, "fick_del": IDAG, "kanal": "BREV"},
        files={"fil": ("overklagande.pdf", _pdf("Jag överklagar förbehållet."), "application/pdf")},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_ov.status_code == 200, r_ov.text
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    ov = dict(c.execute("SELECT * FROM overklagande WHERE begaran_id = ? ORDER BY id DESC LIMIT 1", (KARIN,)).fetchone())
    # Omaskat original i förbehållsbeslut får inte följa med i kammarrättens sammanslagna PDF
    med, _ = overklagande.urval_handlingar(c, ov)
    assert med == []
    c.close()

    # Starta omprövning och lyft förbehållet helt -> överklagandet ska förfalla (FORFALLEN)
    _roll(client, "BESLUTSFATTARE")
    r_st = _post(client, f"/api/overklaganden/{ov['id']}/omprovning", {})
    assert r_st.status_code == 200, r_st.text

    r_ny = _post(client, f"/api/begaran/{KARIN}/beslut", {
        "typ": "UTLAMNANDE",
        "sekretess_utlamnas": "1",
        "onskad_form": "HAMTAS",
        "motivering": "Efter omprövning lämnas handlingen ut utan förbehåll.",
        "andra_system": "1",
        "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1",
        "step_up": KOD["BESLUTSFATTARE"][1],
    })
    assert r_ny.status_code == 200, r_ny.text
    assert r_ny.json().get("omprovning") == "FORFALLEN"


def test_f8_omprovning_far_inte_lagga_till_nytt_forbehall(env):
    client, db = env
    _roll(client, "BESLUTSFATTARE")
    _satta_sokande(client, KARIN, "Forskare Forskarsson", form="HAMTAS")
    c = sqlite3.connect(db)
    mask_ids = [
        r[0] for r in c.execute(
            "SELECT m.id FROM maskning m JOIN fil f ON f.id = m.fil_id "
            "JOIN begaran_handling bh ON bh.handling_id = f.handling_id "
            "WHERE bh.begaran_id = ? AND m.status = 'FORSLAG'", (KARIN,)
        )
    ]
    c.close()
    # Första beslutet: DELVIS_AVSLAG utan förbehåll
    r1 = _post(client, f"/api/begaran/{KARIN}/beslut", {
        "typ": "DELVIS_AVSLAG",
        "maskning_ids": [str(m) for m in mask_ids],
        "sekretess_utlamnas": "0",
        "onskad_form": "HAMTAS",
        "motivering": "Annan elevs namn maskas.",
        "andra_system": "1",
        "lagrum_varje_ruta": "1",
        "resten_lamnas_ut": "1",
        "step_up": KOD["BESLUTSFATTARE"][1],
    })
    assert r1.status_code == 200, r1.text

    # Överklaga och påbörja omprövning
    _roll(client, "ADMIN")
    r_ov = client.post(
        f"/api/begaran/{KARIN}/overklagande",
        data={"kom_in": IDAG, "fick_del": IDAG, "kanal": "BREV"},
        files={"fil": ("overklagande2.pdf", _pdf("Överklagar maskningen."), "application/pdf")},
        headers=_h(client),
        follow_redirects=False,
    )
    assert r_ov.status_code == 200, r_ov.text
    c = sqlite3.connect(db)
    ov_id = c.execute("SELECT id FROM overklagande WHERE begaran_id = ? ORDER BY id DESC LIMIT 1", (KARIN,)).fetchone()[0]
    c.close()

    _roll(client, "BESLUTSFATTARE")
    assert _post(client, f"/api/overklaganden/{ov_id}/omprovning", {}).status_code == 200

    # Försök lägga till förbehåll under omprövning -> ska nekas (400)
    r_bad = _post(client, f"/api/begaran/{KARIN}/beslut", _forbehall_data(onskad_form="HAMTAS"))
    assert r_bad.status_code == 400
    assert "förbehåll" in r_bad.text.lower()


def test_ai_forbehall_kontroll_behorighet_deterministisk_och_llm(env, monkeypatch):
    client, db = env
    # Behörighet: ADMIN utan delegation, REVISOR och EHT -> 403
    for roll in ("ADMIN", "REVISOR", "EHT"):
        _roll(client, roll)
        r = _post(client, f"/api/begaran/{KARIN}/forbehall-kontroll", {"forbehall": GILTIGT_FORBEHALL})
        assert r.status_code == 403, f"{roll} fick {r.status_code}"

    _roll(client, "BESLUTSFATTARE")
    # Tom text -> 400
    r_tom = _post(client, f"/api/begaran/{KARIN}/forbehall-kontroll", {"forbehall": ""})
    assert r_tom.status_code == 400 and r_tom.headers.get("X-Fel-Falt") == "forbehall"

    # Deterministisk kontroll utan fungerande LLM (elevnamn + för kort text)
    import diarium.formulera as formulera_mod

    async def offline(*a, **k):
        raise RuntimeError("LLM offline")
    monkeypatch.setattr(formulera_mod, "_llm", offline)

    c = sqlite3.connect(db)
    elev = c.execute("SELECT namn FROM person WHERE typ = 'ELEV' ORDER BY id LIMIT 1").fetchone()[0]
    c.close()
    _satta_sokande(client, KARIN, "Forskare Forskarsson", form="HAMTAS")
    r_det = _post(client, f"/api/begaran/{KARIN}/forbehall-kontroll", {
        "forbehall": f"Gäller {elev}.",
        "forbehall_lagrum": "OSL 23:2 st.2",
    })
    assert r_det.status_code == 200, r_det.text
    assert "X-Klart" not in r_det.headers
    body = r_det.json()
    assert body["ok"] is False
    assert body["ai_svarade"] is False
    assert any("namn" in v.lower() for v in body["varningar"])

    # Med mockad LLM som godkänner giltigt förbehåll
    async def bra_llm(*a, **k):
        return {
            "bedomning": "OK",
            "kommentar": "Förbehållet är tydligt, avgränsat till syftet och innehåller inga elevnamn.",
            "forslag": "",
        }
    monkeypatch.setattr(formulera_mod, "_llm", bra_llm)
    r_ok = _post(client, f"/api/begaran/{KARIN}/forbehall-kontroll", {
        "forbehall": GILTIGT_FORBEHALL,
        "forbehall_lagrum": "OSL 23:2 st.2",
        "motivering": MOTIVERING,
    })
    assert r_ok.status_code == 200, r_ok.text
    body_ok = r_ok.json()
    assert body_ok["ok"] is True
    assert body_ok["ai_svarade"] is True
    assert body_ok["varningar"] == []
    assert "tydligt" in body_ok["kommentar"]
