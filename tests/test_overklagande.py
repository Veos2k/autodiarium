"""Överklagande av ett beslut: registrera, rättidsprövning, yttrande, paket till kammarrätten, avvisning, dom,
korshänvisningar mellan ärenden, kammarrättsinställning, omprövning och raden på Idag."""
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_begaran_ko import _beslut, _id, _karins_begaran, _klient, _post
from test_ui_flows import env, logga_in, rader  # noqa: F401

BO_KOD = "beslutsfattare-token"


def _sql(db, sql, *args):
    c = sqlite3.connect(db)
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def _rader(db, sql, *args):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, args)]
    finally:
        c.close()


def _dag(dagar_sedan):
    return (date.today() - timedelta(days=dagar_sedan)).isoformat()


def _beslutat(client, db, masker=1):
    bid = _karins_begaran(db)
    bo = _klient(client, "BESLUTSFATTARE")
    ai = [m["id"] for m in _rader(db, "SELECT id FROM maskning WHERE kalla = 'AI' AND status = 'FORSLAG' ORDER BY id")][:masker]
    r = _beslut(bo, bid, "DELVIS_AVSLAG", ai, BO_KOD)
    assert r.status_code == 200, r.text
    _sql(db, "UPDATE beslut SET beslutat_at = ?", _dag(60) + "T10:00:00+02:00")
    return bid


_n = [0]


def _overklagande_pdf(text="Jag överklagar beslutet."):
    _n[0] += 1
    d = fitz.open()
    d.new_page().insert_textbox(fitz.Rect(50, 50, 545, 792), f"{text} ({_n[0]})", fontsize=11)
    return d.tobytes()


def _overklaga(c, bid, kom_in=None, fick_del=None, data=None, namn="overklagande.pdf", mime="application/pdf", kanal="BREV"):
    return c.post(f"/api/begaran/{bid}/overklagande", files={"fil": (namn, data or _overklagande_pdf(), mime)},
                  data={"kom_in": kom_in or _dag(0), "fick_del": fick_del or _dag(5), "kanal": kanal},
                  headers={"X-CSRF": c.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)


def _registrerat(client, db, kom_in=None, fick_del=None, masker=1):
    bid = _beslutat(client, db, masker)
    r = _overklaga(_klient(client, "ADMIN"), bid, kom_in, fick_del)
    assert r.status_code == 200, r.text
    return bid, r.json()["overklagande_id"], r.json()["arende_id"]


def _form(c, url, data=None, **kw):
    return c.post(url, data=data or {}, headers={"X-CSRF": c.cookies.get("csrf"), "HX-Request": "true"},
                  follow_redirects=False, **kw)


def _yttrande(bo, oid, skal="Uppgiften skyddas av 23 kap. 2 § OSL."):
    return _form(bo, f"/api/overklaganden/{oid}/yttrande",
                 {"beslutet": "Skolan lämnade ut utredningen men maskade ett namn.",
                  "asikt": "Beslutet ska stå fast.", "skal": skal})


def _sida(c, url):
    r = c.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _pdf_text(db, handling_id):
    from diarium.store import get_store
    sha = rader(db, f"SELECT sha256 FROM fil WHERE handling_id = {handling_id} ORDER BY id LIMIT 1")
    d = fitz.open(stream=get_store().read(sha), filetype="pdf")
    return " ".join("".join(s.get_text() for s in d).split()), d.page_count


def _beslutstext(db, beslut_id):
    fil = rader(db, f"SELECT dokument_fil_id FROM beslut WHERE id = {beslut_id}")
    return _pdf_text(db, rader(db, f"SELECT handling_id FROM fil WHERE id = {fil}"))[0]


def _satt_kammarratt(client, namn):
    return _form(_klient(client, "ADMIN"), "/api/installningar/uppgifter", {"kammarratt": namn})


def _dom(c, oid, utfall="BIFOLLS", datum=None, data=None, namn="dom.pdf", mime="application/pdf"):
    return c.post(f"/api/overklaganden/{oid}/dom", files={"fil": (namn, data or _overklagande_pdf("Dom"), mime)},
                  data={"utfall": utfall, "datum": datum or _dag(0)},
                  headers={"X-CSRF": c.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)


def _ompr_start(c, oid):
    return _form(c, f"/api/overklaganden/{oid}/omprovning")


def _forslag(db):
    return [m["id"] for m in _rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id")]


def _nytt_beslut(c, bid, typ, mask_ids):
    return _beslut(c, bid, typ, mask_ids, BO_KOD)


def _overlamnat_med_tva_masker(client, db):
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo = _klient(client, "BESLUTSFATTARE")
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    return bid, oid, aid


def test_rattidsprovning_helgdagar_aftnar_och_kammarratt_mallar():
    """Rättidsprövning (3 veckor, helger, aftnar, 45 § st. 2 undantagen) samt standardkammarrätt & mallar."""
    from diarium.katalog import ladda_mallar
    from diarium.overklagande import rattidsprovning, sista_dag
    from diarium.service import STANDARD_KAMMARRATT, ar_arbetsdag

    d = date.fromisoformat
    for f, s in (("2027-03-04", "2027-03-25"), ("2027-03-05", "2027-03-30"), ("2027-03-06", "2027-03-30"),
                 ("2027-03-07", "2027-03-30"), ("2027-04-15", "2027-05-07"), ("2027-04-10", "2027-05-03"),
                 ("2027-12-03", "2027-12-27")):
        assert sista_dag(d(f)) == d(s)

    ov = {"fick_del_at": "2027-03-04", "inkom_at": "2027-03-25", "hanvisning_fel": 0}
    assert rattidsprovning(ov)["i_tid"] and rattidsprovning(ov)["text"] == "Kom in i tid"
    ov["inkom_at"] = "2027-03-26"
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and rp["kan_avvisas"] and rp["text"] == "Kom in för sent (sista dag var 2027-03-25)"
    ov["hanvisning_fel"] = 1
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and not rp["kan_avvisas"] and rp["skickas_vidare"]
    ov.update(fick_del_at="2027-03-06", inkom_at="2027-03-30", hanvisning_fel=0)
    assert rattidsprovning(ov)["i_tid"] and "arbetsdag" in rattidsprovning(ov)["flytt"]
    ov = {"fick_del_at": "2027-03-04", "inkom_at": "2027-03-26", "hanvisning_fel": 0, "kr_inkom": 1, "kr_inkom_at": None}
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and not rp["kan_avvisas"] and rp["skickas_vidare"] and rp["kr_inkom"]
    assert [u["kod"] for u in rp["undantag"]] == ["kammarratt"] and "45 § andra stycket 2" in rp["undantag_text"]
    ov["hanvisning_fel"] = 1
    rp = rattidsprovning(ov)
    assert [u["kod"] for u in rp["undantag"]] == ["hanvisning", "kammarratt"] and "45 § andra stycket 1" in rp["undantag_text"]
    ov.update(kr_inkom=0, inkom_at="2027-03-25")
    rp = rattidsprovning(ov)
    assert rp["i_tid"] and rp["skickas_vidare"] and not rp["kan_avvisas"]

    for fick_del, nominell, sista, vad in [
        ("2027-12-03", "2027-12-24", "2027-12-27", "julafton"),
        ("2028-12-03", "2028-12-24", "2028-12-27", "julafton söndag"),
        ("2029-12-03", "2029-12-24", "2029-12-27", "julafton måndag"),
        ("2031-12-03", "2031-12-24", "2031-12-29", "julafton onsdag"),
        ("2028-06-02", "2028-06-23", "2028-06-26", "midsommarafton"),
        ("2029-06-01", "2029-06-22", "2029-06-25", "midsommarafton 2029"),
        ("2030-05-31", "2030-06-21", "2030-06-24", "midsommarafton 2030"),
        ("2027-12-10", "2027-12-31", "2028-01-03", "nyårsafton"),
        ("2029-12-10", "2029-12-31", "2030-01-02", "nyårsafton 2029"),
        ("2028-12-10", "2028-12-31", "2029-01-02", "nyårsafton 2028"),
    ]:
        assert d(fick_del) + timedelta(weeks=3) == d(nominell) and sista_dag(d(fick_del)) == d(sista) and sista_dag(d(fick_del)).weekday() < 5, vad

    for dag in ("2027-12-24", "2028-12-24", "2029-12-24", "2030-12-24", "2027-12-31", "2028-12-31",
                "2029-12-31", "2030-12-31", "2027-06-25", "2028-06-23", "2029-06-22", "2030-06-21", "2031-06-20"):
        assert not ar_arbetsdag(d(dag)), dag
    assert all(ar_arbetsdag(x) for x in (date(2027, 12, 23), date(2028, 6, 22), date(2027, 12, 30), date(2028, 1, 3), date(2028, 6, 26)))

    for fd, ink, ord_ in (("2027-12-03", "2027-12-27", "julafton"), ("2027-12-10", "2028-01-03", "nyårsafton"), ("2028-06-02", "2028-06-26", "midsommarafton")):
        rp2 = rattidsprovning({"fick_del_at": fd, "inkom_at": ink, "hanvisning_fel": 0})
        assert rp2["sista_dag"] == ink and rp2["i_tid"] and ord_ in rp2["flytt"]
    assert not rattidsprovning({"fick_del_at": "2027-12-03", "inkom_at": "2027-12-28", "hanvisning_fel": 0})["i_tid"]

    assert STANDARD_KAMMARRATT == "Kammarrätten i Stockholm"
    rot = Path(__file__).resolve().parents[1] / "src" / "diarium"
    for fil in ("overklagande.py", "templates/_overklagande.html", "content/mallar/beslut_avvisning_overklagande.md"):
        for rad in (rot / fil).read_text(encoding="utf-8").splitlines():
            assert not ("[kontrollera" in rad and ("helg" in rad or "kammarrätt" in rad.lower())), (fil, rad)
    assert "1930:173" in (rot / "overklagande.py").read_text(encoding="utf-8") and "1977:937" in (rot / "service.py").read_text(encoding="utf-8")
    m = ladda_mallar()
    for namn in ("besvarshanvisning", "beslut_avvisning_overklagande", "oversandelse_kammarratten", "yttrande_overklagande", "underrattelse_kammarratten_omprovning"):
        assert "{{kammarratt}}" in m[namn]["text"] and "kammarratt" in m[namn]["variabler"], namn
    assert "[kontrollera" not in m["beslut_avvisning_overklagande"]["nar_anvands"] + m["beslut_avvisning_overklagande"]["text"]


def test_registrering_validering_korshanvisning_och_kammarratt_installning(env):
    """Registreringsvalidering + eml-uppladdning, manuell korshänvisning och inställning kammarrätt."""
    from diarium.db import connect
    from diarium.service import kammarratt
    client, db = env
    rita, bo, rut = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE"), _klient(client, "REVISOR")

    # 1. Korshänvisningar mellan vanliga ärenden.
    a1 = rader(db, "SELECT id FROM arende WHERE rubrik = 'Kränkande behandling – åk 4B'")
    a2 = rader(db, "SELECT id FROM arende WHERE rubrik = 'Frånvaro – åk 8'")
    nr1, nr2 = rader(db, f"SELECT arende_nr FROM arende WHERE id = {a1}"), rader(db, f"SELECT arende_nr FROM arende WHERE id = {a2}")
    assert _form(bo, f"/api/arenden/{a1}/lank", {"arende_nr": nr2}).status_code == 403
    assert _form(rut, f"/api/arenden/{a1}/lank", {"arende_nr": nr2}).status_code == 403
    assert not _sida(bo, f"/arenden/{a1}").find("form", attrs={"hx-post": f"/api/arenden/{a1}/lank"})
    for dalig in ("", "9999-9999", nr1):
        assert _form(rita, f"/api/arenden/{a1}/lank", {"arende_nr": dalig}).status_code == 400
    assert _form(rita, f"/api/arenden/{a1}/lank", {"arende_nr": nr2}).status_code == 200
    assert _form(rita, f"/api/arenden/{a2}/lank", {"arende_nr": nr1}).status_code == 400
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_lank' AND atgard = 'CREATE'") == 1
    for c, mitt, andra, nr in ((rita, a1, a2, nr2), (bo, a2, a1, nr1)):
        a = _sida(c, f"/arenden/{mitt}").find(id="hor-ihop").find("a", href=f"/arenden/{andra}")
        assert a and a.get_text(strip=True) == f"Hör ihop med ärende {nr}"
    lid = rader(db, "SELECT id FROM arende_lank")
    assert _form(bo, f"/api/arenden/{a2}/lank/{lid}/ta-bort").status_code == 403
    assert _form(rita, f"/api/arenden/{a2}/lank/{lid}/ta-bort").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM arende_lank") == 0
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_lank' AND atgard = 'DELETE'") == 1
    assert not _sida(rita, f"/arenden/{a1}").find(id="hor-ihop").find("ul", class_="lista")

    # 2. Inställning kammarrätt (rullista, logg, 400/403, återställ standard).
    s_inst = _sida(rita, "/installningar")
    falt = s_inst.find("select", id="kammarratt_namn")
    assert falt and falt["name"] == "kammarratt" and falt.find("option", selected=True)["value"] == "Kammarrätten i Stockholm"
    assert [o["value"] for o in falt.find_all("option")] == [
        "Kammarrätten i Stockholm", "Kammarrätten i Göteborg", "Kammarrätten i Sundsvall", "Kammarrätten i Jönköping"]
    assert "Kammarrätt för överklaganden" in s_inst.find(id="kammarratt").get_text() and "1977:937" in s_inst.find(id="kammarratt").get_text()
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'kammarratt'") == "Kammarrätten i Göteborg"
    assert _sida(rita, "/installningar").find("select", id="kammarratt_namn").find("option", selected=True)["value"] == "Kammarrätten i Göteborg"
    ls = _rader(db, "SELECT fore, efter FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'kammarratt'")
    assert len(ls) == 1 and ls[0]["fore"] is None and ls[0]["efter"] == "Kammarrätten i Göteborg"
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'kammarratt'") == 1
    r_xss = _satt_kammarratt(client, "<script>alert(1)</script>")
    assert r_xss.status_code == 400 and r_xss.headers.get("X-Fel-Falt") == "kammarratt"
    assert _satt_kammarratt(client, "x" * 101).status_code == 400
    assert _form(bo, "/api/installningar/uppgifter", {"kammarratt": "Annan"}).status_code == 403
    assert _satt_kammarratt(client, "  ").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'kammarratt'") == 0
    cc = connect(db)
    try:
        assert kammarratt(cc) == "Kammarrätten i Stockholm"
    finally:
        cc.close()

    # 3. Registrering: roller, felaktiga datum/filer, förifyllt expedierad_at, eml-uppladdning, ej dubbel.
    bid = _beslutat(client, db)
    assert _overklaga(bo, bid).status_code == 403 and _overklaga(rut, bid).status_code == 403
    assert bo.get(f"/begaran/{bid}/overklaga").status_code == 403
    for kw in ({"fick_del": _dag(-1)}, {"kom_in": _dag(10), "fick_del": _dag(5)}, {"fick_del": _dag(90)}, {"fick_del": "igår"},
               {"namn": "x.docx", "mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}):
        assert _overklaga(rita, bid, **kw).status_code == 400, kw
    assert rita.post(f"/api/begaran/{bid}/overklagande", data={"kom_in": _dag(0), "fick_del": _dag(5)},
                     headers={"X-CSRF": rita.cookies.get("csrf"), "HX-Request": "true"}).status_code == 400
    assert rader(db, "SELECT COUNT(*) FROM overklagande") == 0 and rader(db, "SELECT COUNT(*) FROM arende_lank") == 0
    _sql(db, "UPDATE begaran SET expedierad_at = ? WHERE id = ?", _dag(4) + "T09:00:00+02:00", bid)
    s_o = _sida(rita, f"/begaran/{bid}/overklaga")
    assert s_o.find("input", attrs={"name": "fick_del"})["value"] == _dag(4) and s_o.find("input", attrs={"name": "kom_in"})["value"] == _dag(0)
    assert s_o.find("input", attrs={"name": "fil"}).has_attr("required")
    assert rader(db, "SELECT COUNT(*) FROM begaran WHERE id = 1 AND status = 'NY'") == 1 and _overklaga(rita, 1).status_code == 400
    eml = b"From: Karin <karin.s@example.se>\nTo: arkiv@skolan.example\nSubject: Jag overklagar\nMessage-ID: <overk-1@example.se>\n\nJag overklagar beslutet.\n"
    assert _overklaga(rita, bid, data=eml, namn="overklagande.eml", mime="message/rfc822").status_code == 200
    assert rader(db, "SELECT kanal FROM handling WHERE arende_id = (SELECT arende_id FROM overklagande)") == "MEJL"
    assert _overklaga(rita, bid).status_code == 400


def test_hela_livscykeln_i_tid_knappar_idag_yttrande_paket_och_dom(env):
    """End-to-end i tid: knappar/Idag -> registrering/logg/korshänvisning -> yttrande -> maskat paket -> dom (BIFOLLS_DELVIS) -> åtgärdad."""
    from diarium.store import get_store
    client, db = env
    bid = _beslutat(client, db)
    rita, bo, rut = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE"), _klient(client, "REVISOR")

    # 1. Före överklagande: knapp bara för registratorn, inget på Idag.
    knapp = f"/begaran/{bid}/overklaga"
    assert _sida(rita, f"/begaran/{bid}").find("a", href=knapp, string="Registrera överklagande")
    assert not _sida(bo, f"/begaran/{bid}").find("a", href=knapp)
    assert "Överklagande" not in _sida(rita, "/").find(id="att-gora").get_text()
    assert rita.get(knapp).status_code == 200 and rita.get("/begaran/99999/overklaga").status_code == 404

    # 2. Registrera överklagande i tid: sidor, logg, notiser, korshänvisning, Idag och 400-spärrar.
    r = _overklaga(rita, bid)
    assert r.status_code == 200, r.text
    oid, aid = r.json()["overklagande_id"], r.json()["arende_id"]
    ursprung = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    nr_beslut, nr_nytt = rader(db, f"SELECT arende_nr FROM arende WHERE id = {ursprung}"), rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")

    s = _sida(rita, f"/arenden/{aid}")
    ruta = s.find(id="overklagande")
    assert "Överklagad – rättidsprövas" in ruta.get_text() and "Kom in i tid" in ruta.get_text() and "Kom in för sent" not in ruta.get_text()
    assert "Besvärshänvisningen" in ruta.get_text() and ruta.find("input", attrs={"name": "hanvisning_fel"})
    assert s.find("h2", string="Överklagande av beslut i ärende " + nr_beslut)
    assert not s.find("textarea", id="y-skal") and "Bo Beslutsfattare" in ruta.get_text()
    h0 = _rader(db, f"SELECT riktning, beskrivning, granskad_av FROM handling WHERE arende_id = {aid}")
    assert len(h0) == 1 and h0[0]["riktning"] == "INKOMMEN" and h0[0]["beskrivning"].startswith("Överklagande av beslut i ärende") and h0[0]["granskad_av"]
    b_s = _sida(rita, f"/begaran/{bid}")
    assert "Överklagad – rättidsprövas" in b_s.find("dl", class_="uppgifter").get_text()
    assert b_s.find(id="overklagande").find("a", href=f"/arenden/{aid}#overklagande") and not b_s.find("a", href=knapp)
    assert rader(db, f"SELECT rubrik FROM arende WHERE id = {aid}") == f"Överklagande av beslut i ärende {nr_beslut}"
    rad = _rader(db, "SELECT * FROM arende_lank")
    assert len(rad) == 1 and rad[0]["typ"] == "OVERKLAGANDE_AV" and rad[0]["from_id"] == aid
    for tabell in ("arende", "arende_lank", "overklagande"):
        assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = '{tabell}' AND atgard = 'CREATE'") >= 1
    efter = json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND atgard = 'CREATE'"))
    assert efter["i_tid"] is True and efter["begaran_id"] == bid
    bo_id = _id(db, "BESLUTSFATTARE")
    n = _rader(db, f"SELECT skal, lank FROM notis WHERE anvandare_id = {bo_id} AND skal LIKE '%överklagats%'")
    assert len(n) == 1 and nr_beslut in n[0]["skal"] and nr_nytt in n[0]["skal"] and n[0]["lank"] == f"/arenden/{aid}#overklagande"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%överklagats%'") == 1
    assert _sida(bo, "/").find(id="sedan-sist").find("a", href=f"/arenden/{aid}#overklagande")
    nytt = s.find(id="hor-ihop")
    assert nytt.find("a", href=f"/arenden/{ursprung}").get_text(strip=True) == f"Överklagande av beslut i ärende {nr_beslut}"
    assert _sida(rita, f"/arenden/{ursprung}").find(id="hor-ihop").find("a", href=f"/arenden/{aid}").get_text(strip=True) == f"Beslutet överklagades: ärende {nr_nytt}"
    assert not nytt.find("button", string="Ta bort kopplingen")
    assert _form(rita, f"/api/arenden/{aid}/lank/{rad[0]['id']}/ta-bort").status_code == 400
    r_av = _form(bo, f"/api/overklaganden/{oid}/avvisa", {"step_up": BO_KOD})
    assert r_av.status_code == 400 and "i tid" in r_av.json()["detail"] and "Avvisa överklagandet" not in _sida(bo, f"/arenden/{aid}").get_text()
    assert _dom(rita, oid).status_code == 400 and all(c_.get(f"/arenden/{aid}").status_code == 200 for c_ in (rita, bo, rut))

    # Idag i väntan på yttrande.
    bo_rad = _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert bo_rad and nr_nytt in bo_rad.get_text() and "Skriv skolans yttrande" in bo_rad.get_text()
    assert "väntar på yttrande" in _sida(rita, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()
    assert not _sida(rut, "/").find("a", href=f"/arenden/{aid}#overklagande")

    # 3. Yttrande & paket: behörighet, krav på skäl, PDF, maskade men aldrig omaskade handlingar.
    assert _yttrande(rita, oid).status_code == 403 and _form(rita, f"/api/overklaganden/{oid}/paket").status_code == 403
    assert rita.get(f"/api/overklaganden/{oid}/yttrande.pdf").status_code == 403
    assert "yttrande" in _form(bo, f"/api/overklaganden/{oid}/paket").json()["detail"].lower()
    s_bo = _sida(bo, f"/arenden/{aid}")
    assert s_bo.find("textarea", id="y-beslutet").get_text(strip=True).startswith("Skolan lämnade ut handlingarna") and not s_bo.find("input", id="p-kammarratt")
    assert _form(bo, f"/api/overklaganden/{oid}/yttrande", {"beslutet": "a", "asikt": "b", "skal": ""}).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 400
    assert _yttrande(bo, oid).status_code == 200
    pdf = bo.get(f"/api/overklaganden/{oid}/yttrande.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERKLAGAD"
    assert "Skapa paketet" in _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()
    s_bo2 = _sida(bo, f"/arenden/{aid}")
    assert not s_bo2.find("input", attrs={"name": "kammarratt"})
    assert "Skolans yttrande" in s_bo2.find("form", id="paket").get_text(" ", strip=True) and "(maskad)" in s_bo2.find("form", id="paket").get_text(" ", strip=True)

    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 200
    assert not _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "OVERLAMNAD" and o["overlamnad_at"] == _dag(0) and o["kammarratt"] == "Kammarrätten i Stockholm"
    h = _rader(db, f"SELECT id, riktning, beskrivning, mottagare FROM handling WHERE arende_id = {aid} ORDER BY id")
    assert [x["riktning"] for x in h] == ["INKOMMEN", "UPPRATTAD", "UPPRATTAD"]
    assert h[2]["id"] == o["paket_handling_id"] and h[1]["id"] == o["yttrande_handling_id"]
    assert h[2]["beskrivning"].startswith("Paket till kammarrätten") and h[2]["mottagare"] == "Kammarrätten i Stockholm"
    text, sidor = _pdf_text(db, o["paket_handling_id"])
    assert sidor >= 5 and "Överlämnande av överklagande till Kammarrätten i Stockholm" in text and "Uppgiften skyddas av 23 kap. 2 § OSL." in text
    for r_ in ("Bilaga 1. Överklagandet", "Bilaga 2. Skolans yttrande", "Bilaga 3. Beslutet", "Bilaga 4. Utredning"):
        assert r_ in text, r_
    maskad_doc = fitz.open(stream=get_store().read(rader(db, "SELECT sha256 FROM fil WHERE roll = 'MASKERAD'")), filetype="pdf")
    paket_doc = fitz.open(stream=get_store().read(rader(db, f"SELECT sha256 FROM fil WHERE handling_id = {o['paket_handling_id']}")), filetype="pdf")
    sista = paket_doc[paket_doc.page_count - 1]
    assert "Noah" not in text and "Noah" not in sista.get_text()
    assert paket_doc.extract_image(sista.get_images()[0][0])["image"] == maskad_doc.extract_image(maskad_doc[0].get_images()[0][0])["image"]
    orig_sha = rader(db, "SELECT sha256 FROM fil WHERE ursprungsnamn = 'dokument_1.pdf' AND roll = 'ORIGINAL'")
    assert "Noah Berg" in " ".join("".join(p.get_text() for p in fitz.open(stream=get_store().read(orig_sha), filetype="pdf")).split())
    ruta_ov = _sida(rita, f"/arenden/{aid}").find(id="overklagande")
    assert "Överlämnad till kammarrätten" in ruta_ov.get_text() and "skyndsamt" in ruta_ov.get_text() and ruta_ov.find("a", string="Öppna paketet (PDF)")
    assert "Överlämnad till kammarrätten" in _sida(rita, f"/begaran/{bid}").find("dl", class_="uppgifter").get_text()
    assert json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND efter LIKE '%OVERLAMNAD%'"))["paket_handling_id"] == o["paket_handling_id"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal LIKE 'Paketet till kammarrätten%skyndsamt%'") == 1
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 400

    # 4. Dom (BIFOLLS_DELVIS): validering, status, notis, Idag och dom-atgardad.
    assert _dom(rut, oid).status_code == 403 and _dom(rita, oid, utfall="VETEJ").status_code == 400
    assert _dom(rita, oid, datum=_dag(-3)).status_code == 400 and _dom(rita, oid, datum=_dag(5)).status_code == 400
    assert _sida(rita, f"/arenden/{aid}").find("form", id="dom")
    assert _dom(rita, oid, "BIFOLLS_DELVIS").status_code == 200
    o2 = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o2["status"] == "AVGJORD" and o2["dom_utfall"] == "BIFOLLS_DELVIS" and o2["dom_at"] == _dag(0)
    hd = _rader(db, f"SELECT riktning, arende_id, avsandare FROM handling WHERE id = {o2['dom_handling_id']}")[0]
    assert hd == {"riktning": "INKOMMEN", "arende_id": aid, "avsandare": "Kammarrätten i Stockholm"}
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND efter LIKE '%AVGJORD%'") == 1
    assert "Avgjord" in _sida(rita, f"/arenden/{aid}").find(id="overklagande").get_text() and _dom(rita, oid).status_code == 400
    steg = "Kammarrätten har ändrat beslutet: lämna ut enligt domen."
    b_d = _sida(rita, f"/begaran/{bid}")
    assert steg in b_d.find("div", class_="notis").get_text() and "Avgjord" in b_d.find("dl", class_="uppgifter").get_text()
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%{steg}%'") == 1
    assert "lämna ut enligt domen" in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert _form(rita, f"/api/overklaganden/{oid}/dom-atgardad").status_code == 200
    assert "lämna ut enligt domen" not in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert not _sida(rita, f"/begaran/{bid}").find("div", class_="notis varning")
    assert _form(rita, f"/api/overklaganden/{oid}/dom-atgardad").status_code == 200


def test_paket_utelamnar_omaskat_sekretessoriginal_och_dom_som_avslar(env):
    """Omaskat original med sekretess tas aldrig med i paketet; avslag i dom ändrar inget och tillåter nytt överklagande."""
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    orig = rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf' AND roll = 'ORIGINAL'")
    beslut = _rader(db, f"SELECT id, omfattning FROM beslut WHERE arende_id = (SELECT arende_id FROM begaran WHERE id = {bid})")[0]
    om = json.loads(beslut["omfattning"])
    om["fil_ids"] = [orig]
    _sql(db, "UPDATE beslut SET omfattning = ? WHERE id = ?", json.dumps(om), beslut["id"])
    assert _yttrande(bo, oid).status_code == 200 and _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    text, _ = _pdf_text(db, rader(db, f"SELECT paket_handling_id FROM overklagande WHERE id = {oid}"))
    assert "Noah" not in text and "Det här följer inte med" in text and "Utredning" in text

    assert _dom(rita, oid, "AVSLOGS").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal LIKE '%Kammarrätten har ändrat%'") == 0
    assert not _sida(rita, f"/begaran/{bid}").find("div", class_="notis varning")
    assert "avslogs" in _sida(rita, f"/begaran/{bid}").find(id="overklagande").get_text()
    assert _form(rita, f"/api/overklaganden/{oid}/dom-atgardad").status_code == 400
    assert _sida(rita, f"/begaran/{bid}").find("a", href=f"/begaran/{bid}/overklaga")


def test_for_sent_undantag_45_och_paket(env):
    """45 § st. 2 undantagen (fel besvärshänvisning + kom in till kammarrätten i tid), roller, audit och pakettext."""
    from diarium.overklagande import sista_dag
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    url_av = f"/api/overklaganden/{oid}/avvisa"

    # 1. Fel besvärshänvisning hindrar avvisning; revisorn får 403.
    assert _form(_klient(client, "REVISOR"), f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30)}).status_code == 403
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "hanvisning_fel": "1"}).status_code == 200
    assert rader(db, f"SELECT hanvisning_fel FROM overklagande WHERE id = {oid}") == 1
    s1 = _sida(bo, f"/arenden/{aid}")
    assert "Avvisa överklagandet" not in s1.get_text() and "inte avvisas" in s1.find(id="overklagande").get_text(" ", strip=True) and s1.find("textarea", id="y-skal")
    r_av1 = _form(bo, url_av, {"step_up": BO_KOD})
    assert r_av1.status_code == 400 and "45 §" in r_av1.json()["detail"] and rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERKLAGAD"

    # 2. Båda undantagen samtidigt, avmarkering, sedan 45 § st. 2 p. 2 (kammarrätten) med datumvalidering och paket.
    assert _form(rita, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "hanvisning_fel": "1", "kr_inkom": "1"}).status_code == 200
    t_bada = _sida(bo, f"/arenden/{aid}").find(id="rattid-undantag").get_text(" ", strip=True)
    assert "45 § andra stycket 1 förvaltningslagen" in t_bada and "45 § andra stycket 2 förvaltningslagen" in t_bada
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "kr_inkom_at": _dag(25)}).status_code == 200
    assert _rader(db, f"SELECT hanvisning_fel, kr_inkom, kr_inkom_at FROM overklagande WHERE id = {oid}")[0] == {"hanvisning_fel": 0, "kr_inkom": 0, "kr_inkom_at": None}
    s_kr = _sida(bo, f"/arenden/{aid}")
    assert s_kr.find("input", attrs={"name": "kr_inkom"}) and s_kr.find("input", attrs={"name": "kr_inkom_at"}) and s_kr.find("button", string="Avvisa överklagandet")
    assert "Överklagandet kom in till kammarrätten inom tre veckor" in s_kr.find(id="overklagande").get_text(" ", strip=True)

    sd = sista_dag(date.today() - timedelta(days=30))
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "kr_inkom": "1", "kr_inkom_at": (sd + timedelta(days=1)).isoformat()}).status_code == 400
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "kr_inkom": "1", "kr_inkom_at": _dag(40)}).status_code == 400
    assert rader(db, f"SELECT kr_inkom FROM overklagande WHERE id = {oid}") == 0
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "kr_inkom": "1", "kr_inkom_at": sd.isoformat()}).status_code == 200
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["kr_inkom"] == 1 and o["kr_inkom_at"] == sd.isoformat() and o["hanvisning_fel"] == 0
    s_u = _sida(bo, f"/arenden/{aid}")
    assert "Avvisa överklagandet" not in s_u.get_text() and s_u.find("textarea", id="y-skal")
    utext = s_u.find(id="rattid-undantag").get_text(" ", strip=True)
    assert "får inte avvisas" in utext and "45 § andra stycket 2 förvaltningslagen" in utext and sd.isoformat() in utext
    r_av2 = _form(bo, url_av, {"step_up": BO_KOD})
    assert r_av2.status_code == 400 and "45 §" in r_av2.json()["detail"] and "kammarrätten" in r_av2.json()["detail"]
    assert rader(db, "SELECT COUNT(*) FROM beslut WHERE typ = 'AVVISNING'") == 0
    ls = _rader(db, f"SELECT fore, efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Rättidsprövning ändrad' ORDER BY id")
    assert len(ls) == 4 and json.loads(ls[-1]["efter"])["kr_inkom"] == 1 and json.loads(ls[-1]["efter"])["kan_avvisas"] is False and json.loads(ls[-1]["fore"])["kr_inkom"] == 0
    assert _yttrande(bo, oid).status_code == 200 and _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    ptxt, _ = _pdf_text(db, rader(db, f"SELECT paket_handling_id FROM overklagande WHERE id = {oid}"))
    assert "skolan avvisar det inte" in ptxt and "45 § andra stycket 2 förvaltningslagen" in ptxt and "inom tre veckor" in ptxt and "Det kom in i tid" not in ptxt


def test_for_sent_avvisning_standard_och_andrad_kammarratt(env):
    """För sent överklagande: Idag, step-up, standardavvisning (Stockholm) + ändrad kammarrätt (Göteborg) i avvisning & paket."""
    from diarium.overklagande import sista_dag
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")

    # Standardkammarrätten står i det första beslutets besvärshänvisning.
    t_b0 = _beslutstext(db, rader(db, "SELECT MAX(id) FROM beslut"))
    assert "Så överklagar du" in t_b0 and "överklaga det till Kammarrätten i Stockholm" in t_b0 and "{{" not in t_b0

    sida = _sida(rita, f"/arenden/{aid}").find(id="overklagande").get_text(" ", strip=True)
    assert f"sista dag var {sista_dag(date.today() - timedelta(days=30)).isoformat()}" in sida and "Avvisa överklagandet" not in sida
    bo_s = _sida(bo, f"/arenden/{aid}")
    assert bo_s.find("button", string="Avvisa överklagandet") and not bo_s.find("textarea", id="y-skal") and not bo_s.find(id="omprovning")
    assert "Kammarrätten i Stockholm" in bo_s.find(id="overklagande").get_text(" ", strip=True)
    assert "för sent" in _ompr_start(bo, oid).json()["detail"]
    bo_rad = _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert bo_rad and "kom in för sent" in bo_rad.get_text() and "Avvisa" in bo_rad.get_text()
    assert "avvisning" in _sida(rita, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()

    url = f"/api/overklaganden/{oid}/avvisa"
    assert _form(rita, url, {"step_up": "admin-token"}).status_code == 403
    prog = {"X-CSRF": bo.cookies.get("csrf"), "HX-Request": "true", "Authorization": f"Bearer {BO_KOD}"}
    for fel in ("fel", ""):
        assert bo.post(url, data={"step_up": fel}, headers=prog, follow_redirects=False).status_code == 403
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "x"}).status_code == 400
    assert _form(bo, f"/api/overklaganden/{oid}/yttrande", {"beslutet": "a", "asikt": "b", "skal": "c"}).status_code == 400
    assert _form(bo, url, {"step_up": BO_KOD}).status_code == 200
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "AVVISAD" and o["avvisad_at"] == _dag(0)
    t_av, _ = _pdf_text(db, o["avvisning_handling_id"])
    assert "45 § förvaltningslagen" in t_av and "6 kap. 11 § offentlighets- och sekretesslagen" in t_av
    assert "Överklagandet avvisas" in t_av and "Så överklagar du" in t_av and "{{" not in t_av and t_av.count("Kammarrätten i Stockholm") >= 2
    assert "tre veckor från den dag du fick del av det här beslutet" in t_av and "Domstolen prövar bara om ditt första överklagande kom in i tid" in t_av
    assert "Beslutet hade en riktig besvärshänvisning" in t_av and "inte kommit in till Kammarrätten i Stockholm" in t_av
    h = _rader(db, f"SELECT riktning, arende_id FROM handling WHERE id = {o['avvisning_handling_id']}")[0]
    assert h == {"riktning": "UPPRATTAD", "arende_id": aid}
    b = _rader(db, f"SELECT typ, beslutsfattare, dokument_fil_id FROM beslut WHERE arende_id = {aid}")
    assert len(b) == 1 and b[0]["typ"] == "AVVISNING" and b[0]["beslutsfattare"] == str(_id(db, "BESLUTSFATTARE")) and b[0]["dokument_fil_id"]
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'beslut' AND atgard = 'DECIDE' AND efter LIKE '%AVVISNING%'") == 1
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    assert "Avvisad" in _sida(rita, f"/arenden/{aid}").find(id="overklagande").get_text() and "Avvisad" in _sida(rita, f"/begaran/{bid}").find("dl", class_="uppgifter").get_text()
    assert _form(bo, url, {"step_up": BO_KOD}).status_code == 400

    # Ändrad inställning (Göteborg): ny avvisning på samma beslut använder Göteborg överallt.
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    r2 = _overklaga(rita, bid, kom_in=_dag(0), fick_del=_dag(30))
    assert r2.status_code == 200
    oid2, aid2 = r2.json()["overklagande_id"], r2.json()["arende_id"]
    assert _form(bo, f"/api/overklaganden/{oid2}/avvisa", {"step_up": BO_KOD}).status_code == 200
    t_gbg, _ = _pdf_text(db, rader(db, f"SELECT avvisning_handling_id FROM overklagande WHERE id = {oid2}"))
    assert "överklaga det till Kammarrätten i Göteborg" in t_gbg and "skickar det sedan till Kammarrätten i Göteborg" in t_gbg
    assert "Skriv till Exempelskolan AB – inte direkt till domstolen" in t_gbg and "[kontrollera" not in t_gbg
    assert "Stockholm" not in t_gbg.replace("Box 123, 123 45 Exempelstad", "")
    assert "Kammarrätten i Göteborg" in _sida(rita, f"/arenden/{aid2}").find(id="overklagande").get_text(" ", strip=True)


def test_paketet_yttrandet_och_domen_anvander_kammarratten_fran_installningen(env):
    client, db = env
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    bid, oid, aid = _registrerat(client, db)
    t_b = _beslutstext(db, rader(db, "SELECT MAX(id) FROM beslut"))
    assert "överklaga det till Kammarrätten i Göteborg" in t_b and "skickar det sedan till Kammarrätten i Göteborg" in t_b
    assert "Stockholm" not in t_b.replace("Box 123, 123 45 Exempelstad", "")
    bo = _klient(client, "BESLUTSFATTARE")
    assert _yttrande(bo, oid).status_code == 200
    s = _sida(bo, f"/arenden/{aid}")
    assert not s.find("input", attrs={"name": "kammarratt"})
    paket = s.find("form", id="paket")
    assert "Kammarrätten i Göteborg" in paket.get_text(" ", strip=True) and paket.find("a", href="/installningar#kammarratt")
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Umeå"}).status_code == 200
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["kammarratt"] == "Kammarrätten i Göteborg"
    text, _ = _pdf_text(db, o["paket_handling_id"])
    assert "Överlämnande av överklagande till Kammarrätten i Göteborg" in text and "Umeå" not in text and "Stockholm" not in text
    assert "Yttrande till Kammarrätten i Göteborg" in _pdf_text(db, o["yttrande_handling_id"])[0]
    assert rader(db, f"SELECT mottagare FROM handling WHERE id = {o['paket_handling_id']}") == "Kammarrätten i Göteborg"
    assert "Kammarrätten i Göteborg" in _sida(_klient(client, "ADMIN"), f"/arenden/{aid}").find(id="overklagande").get_text(" ", strip=True)
    assert _satt_kammarratt(client, "Kammarrätten i Jönköping").status_code == 200
    assert _dom(_klient(client, "ADMIN"), oid, "AVSLOGS").status_code == 200
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {rader(db, f'SELECT dom_handling_id FROM overklagande WHERE id = {oid}')}") == "Kammarrätten i Göteborg"


def test_omprovning_start_avbryt_sparr_mot_mindre_och_delvis_paket(env):
    """Omprövning: behörighet, UI, avbryt+omstart, spärr mot mindre utlämnande, nollställd leverans och bilaga 4 i paketet."""
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")

    # 1. Behörighet, start, UI, Idag och avbryt.
    s = _sida(bo, f"/arenden/{aid}")
    ruta = s.find(id="omprovning")
    assert ruta and "Ompröva beslutet" in ruta.get_text() and "skyndsamt" in ruta.get_text() and "46 § förvaltningslagen" in ruta.get_text()
    assert ruta.find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"}) and "Ompröva beslutet" in s.find("ol", class_="steg-lista").get_text()
    assert not _sida(rita, f"/arenden/{aid}").find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"})
    assert _ompr_start(rita, oid).status_code == 403 and _ompr_start(_klient(client, "REVISOR"), oid).status_code == 403

    r_st = _ompr_start(bo, oid)
    assert r_st.status_code == 200 and r_st.headers["HX-Redirect"] == f"/beslut/{bid}" and unquote(r_st.headers["X-Klart"]).startswith("Klart. Omprövningen är påbörjad")
    assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 1 and len(_forslag(db)) == 2
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Omprövning av beslutet påbörjad'") == 1
    assert _ompr_start(bo, oid).status_code == 400
    b_s = _sida(bo, f"/beslut/{bid}").find(id=f"b{bid}")
    t_om = b_s.find(id=f"omprovning-{bid}").get_text(" ", strip=True)
    assert all(w in t_om for w in ("mer", "avslå", "skyndsamt", "förfaller")) and not b_s.find("form", class_="maska-form")
    assert "du kan bara ta bort rutor" in b_s.get_text().lower() and b_s.find("button", string="Fatta beslut") and b_s.find("button", string="Avbryt omprövningen")
    assert "Omprövningen pågår" in _sida(bo, f"/arenden/{aid}").find(id="omprovning").get_text() and not _sida(bo, f"/arenden/{aid}").find("textarea", id="y-skal")
    assert _sida(rita, f"/begaran/{bid}").find(id="overklagande").find("a", href=f"/beslut/{bid}")
    rad_bo = _sida(bo, "/").find(id="att-gora").find("a", href=f"/beslut/{bid}")
    assert rad_bo and "pröva beslutet på nytt" in rad_bo.get_text() and "inte fördröja" in rad_bo.get_text()
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 400

    assert _form(rita, f"/api/overklaganden/{oid}/omprovning/avbryt").status_code == 403
    assert _form(bo, f"/api/overklaganden/{oid}/omprovning/avbryt").status_code == 200
    assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 0 and _forslag(db) == []
    assert bo.get(f"/beslut/{bid}", follow_redirects=False).headers["location"] == f"/begaran/{bid}"
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Omprövningen avbruten'") == 1
    assert _sida(bo, f"/arenden/{aid}").find("textarea", id="y-skal") and _form(bo, f"/api/overklaganden/{oid}/omprovning/avbryt").status_code == 400

    # 2. Omstart + spärr mot att lämna ut mindre + nollställd leverans + nytt delvis beslut -> paket med bilaga 4.
    _sql(db, "UPDATE begaran SET status = 'EXPEDIERAD', leverans_skickad_at = '2026-08-01', adress_kontrollerad_at = '2026-08-01', mottagningsbevis_at = '2026-08-05' WHERE id = ?", bid)
    _sql(db, "UPDATE arende SET status = 'AVSLUTAD' WHERE id = (SELECT arende_id FROM begaran WHERE id = ?)", bid)
    forsta = rader(db, "SELECT MAX(id) FROM beslut")
    assert _ompr_start(bo, oid).status_code == 200 and rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD"
    kopior = _forslag(db)
    antal_beslut = rader(db, "SELECT COUNT(*) FROM beslut")

    def nekat(r, *delar):
        assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "typ", r.text
        for d in delar:
            assert d in r.json()["detail"], r.json()["detail"]
        assert rader(db, "SELECT COUNT(*) FROM beslut") == antal_beslut and rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 1

    nekat(_nytt_beslut(bo, bid, "AVSLAG", []), "lämnar inte ut", "bara lämna ut mer")
    nekat(_nytt_beslut(bo, bid, "DELVIS_AVSLAG", kopior), "inte ut mer än det förra")
    _sql(db, "INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status) VALUES (26, 0, 100, 300, 200, 320, 'OSL 23:2 st.2', 'ANVANDARE', 'FORSLAG')")
    ny_ruta = rader(db, "SELECT MAX(id) FROM maskning")
    nekat(_nytt_beslut(bo, bid, "DELVIS_AVSLAG", [kopior[0], ny_ruta]), "döljer mer", "aldrig mindre")
    nekat(_nytt_beslut(bo, bid, "DELVIS_AVSLAG", [ny_ruta]), "döljer mer")
    assert _form(bo, "/api/maskning", {"fil_id": "26", "text": "Noah", "lagrum": "OSL 23:2 st.2"}).status_code == 409
    assert _nytt_beslut(rita, bid, "UTLAMNANDE", []).status_code == 403
    _sql(db, "UPDATE maskning SET status = 'BORTTAGEN' WHERE id = ?", ny_ruta)

    r_ny = _nytt_beslut(bo, bid, "DELVIS_AVSLAG", kopior[:1])
    assert r_ny.status_code == 200 and unquote(r_ny.headers["X-Klart"]).startswith("Klart. Det nya beslutet är fattat. Överklagandet gäller nu det nya beslutet")
    assert _rader(db, f"SELECT status, leverans_skickad_at, adress_kontrollerad_at, mottagningsbevis_at FROM begaran WHERE id = {bid}")[0] == {
        "status": "BESLUTAD", "leverans_skickad_at": None, "adress_kontrollerad_at": None, "mottagningsbevis_at": None}
    fore = json.loads(rader(db, f"SELECT fore FROM audit_logg WHERE tabell = 'begaran' AND rad_id = '{bid}' AND orsak LIKE 'Det nya beslutet%'"))
    assert fore["mottagningsbevis_at"] == "2026-08-05" and fore["leverans_skickad_at"] == "2026-08-01"
    nytt = rader(db, "SELECT MAX(id) FROM beslut")
    assert nytt > forsta and rader(db, f"SELECT status FROM arende WHERE id = (SELECT arende_id FROM begaran WHERE id = {bid})") == "OPPEN"
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "OVERKLAGAD" and o["omprovning_beslut_id"] == nytt and o["omprovning_pagar"] == 0
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "OPPEN" and _overklaga(rita, bid).status_code == 400
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%lämnar ut mer, men inte allt%'") == 1
    assert "Det nya beslutet efter omprövning" in _sida(bo, f"/arenden/{aid}").find(id="nytt-beslut").get_text()
    assert _yttrande(bo, oid).status_code == 200
    assert "Det nya beslutet efter omprövning" in _sida(bo, f"/arenden/{aid}").find("form", id="paket").get_text()
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    o2 = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o2["status"] == "OVERLAMNAD" and o2["kr_ska_underrattas"] == 0
    text, sidor = _pdf_text(db, o2["paket_handling_id"])
    assert sidor >= 6 and "Beslut om delvis utlämnande" in _beslutstext(db, nytt)
    for r_ in ("Bilaga 1. Överklagandet", "Bilaga 2. Skolans yttrande", "Bilaga 3. Beslutet",
               "Bilaga 4. Det nya beslutet efter omprövning", "Bilaga 5. Utredning", "46 § andra stycket förvaltningslagen"):
        assert r_ in text, r_
    assert not _sida(bo, f"/arenden/{aid}").find(id="underratta-kammarratt")


def test_omprovning_utlamna_allt_forfaller_och_efter_avslag(env):
    """Omprövning som lämnar ut allt gör att överklagandet förfaller (brev, logg, Idag); efter avslag får man ej avslå igen."""
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    nr_beslut = rader(db, f"SELECT arende_nr FROM arende WHERE id = (SELECT arende_id FROM begaran WHERE id = {bid})")
    beg_arende = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    forsta = rader(db, "SELECT MAX(id) FROM beslut")
    # Testa även spärren när första beslutet var AVSLAG: nytt avslag nekas men UTLAMNANDE går bra och förfaller.
    _sql(db, "UPDATE beslut SET typ = 'AVSLAG', omfattning = '{}' WHERE id = ?", forsta)
    assert _ompr_start(bo, oid).status_code == 200
    r_av = _nytt_beslut(bo, bid, "AVSLAG", [])
    assert r_av.status_code == 400 and "inte ut mer" in r_av.json()["detail"]

    r = _nytt_beslut(bo, bid, "UTLAMNANDE", [])
    assert r.status_code == 200 and unquote(r.headers["X-Klart"]).startswith("Klart. Det nya beslutet är fattat. Skolan lämnade ut allt")
    nytt = rader(db, "SELECT MAX(id) FROM beslut")
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert nytt > forsta and o["status"] == "FORFALLEN" and o["forfallen_at"] == _dag(0) and o["omprovning_beslut_id"] == nytt
    assert o["omprovning_pagar"] == 0 and o["kr_ska_underrattas"] == 0 and o["omprovning_at"]
    assert rader(db, f"SELECT typ FROM beslut WHERE id = {nytt}") == "UTLAMNANDE" and rader(db, f"SELECT arende_id FROM beslut WHERE id = {nytt}") == beg_arende
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    h = _rader(db, f"SELECT id, riktning, arende_id, beskrivning FROM handling WHERE id = {o['forfallen_handling_id']}")[0]
    assert h["riktning"] == "UPPRATTAD" and h["arende_id"] == aid and "skolan lämnade ut allt" in h["beskrivning"]
    brev, _ = _pdf_text(db, h["id"])
    assert "lämna ut alla handlingar som du begärde" in brev and f"ärende {nr_beslut}" in brev and "något kvar att överklaga" in brev
    assert "{{" not in brev and "underrättar domstolen" not in brev
    assert json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND efter LIKE '%FORFALLEN%'"))["forfallen_handling_id"] == h["id"]
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Skolan har prövat beslutet på nytt'") == 1
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%förföll%'") == 1
    ruta = _sida(rita, f"/arenden/{aid}").find(id="overklagande")
    assert "Förföll – skolan lämnade ut" in ruta.find("h2").get_text() and ruta.find(id="forfallen") and ruta.find("a", href=f"/handlingar/{h['id']}")
    assert not ruta.find(id="underratta-kammarratt") and not ruta.find("form", id="yttrande")
    b_s = _sida(rita, f"/begaran/{bid}")
    assert "Förföll – skolan lämnade ut" in b_s.find("dl", class_="uppgifter").get_text() and not b_s.find("a", href=f"/begaran/{bid}/overklaga")
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "BESLUTAD" and rader(db, f"SELECT status FROM arende WHERE id = {beg_arende}") == "OPPEN"
    assert "skicka beslutet och handlingarna" in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    for c_k in (bo, rita):
        assert not _sida(c_k, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert _overklaga(rita, bid).status_code == 400 and _ompr_start(bo, oid).status_code == 400 and _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 400


def test_omprovning_efter_overlamnande_hel_och_delvis(env):
    """Omprövning efter överlämnande: (1) delvis -> skicka nytt beslut till kammarrätten -> dom; (2) utlämnande allt -> underrätta kammarrätten."""
    client, db = env
    bid, oid, aid = _overlamnat_med_tva_masker(client, db)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    assert _sida(bo, f"/arenden/{aid}").find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"}) and not _sida(bo, f"/arenden/{aid}").find(id="underratta-kammarratt")

    # 1. Delvis omprövning efter överlämnande -> kr_ska_underrattas=1 och påminnelse "Skicka det nya beslutet till domstolen".
    assert _ompr_start(bo, oid).status_code == 200
    assert "Överklagandet är redan skickat till Kammarrätten i Stockholm" in _sida(bo, f"/beslut/{bid}").find(id=f"omprovning-{bid}").get_text(" ", strip=True)
    assert _nytt_beslut(bo, bid, "DELVIS_AVSLAG", _forslag(db)[:1]).status_code == 200
    o1 = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o1["status"] == "OVERLAMNAD" and o1["kr_ska_underrattas"] == 1 and o1["omprovning_beslut_id"]
    ruta1 = _sida(rita, f"/arenden/{aid}").find(id="underratta-kammarratt")
    assert "Skicka det nya beslutet till domstolen" in ruta1.get_text(" ", strip=True)
    assert "Skolan lämnar nu ut mer än förut, men inte allt" in ruta1.find("textarea").get_text() and "46 § andra stycket förvaltningslagen" in ruta1.find("textarea").get_text()
    assert "skicka det nya beslutet till kammarrätten" in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert "Skicka det nya beslutet till Kammarrätten i Stockholm" in rader(db, "SELECT skal FROM notis WHERE skal LIKE '%lämnar ut mer%'")

    # 2. Ytterligare omprövning på samma överlämnade ärende (UTLAMNANDE) -> förföll + underrätta Kammarrätten i Stockholm + inga platshållare.
    assert _ompr_start(bo, oid).status_code == 200
    assert _nytt_beslut(bo, bid, "UTLAMNANDE", []).status_code == 200
    o2 = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o2["status"] == "FORFALLEN" and o2["kr_ska_underrattas"] == 1 and o2["kr_underrattad_at"] is None
    brev, _ = _pdf_text(db, o2["forfallen_handling_id"])
    assert "Överklagandet hade redan skickats till Kammarrätten i Stockholm" in brev and "underrättar domstolen" in brev
    for c_ in (rita, bo):
        ruta = _sida(c_, f"/arenden/{aid}").find(id="underratta-kammarratt")
        assert ruta and "Underrätta Kammarrätten i Stockholm" in ruta.get_text(" ", strip=True) and "Göteborg" not in ruta.get_text()
        t_u = ruta.find("textarea").get_text()
        assert all(w in t_u for w in ("Skolan har ändrat det överklagade beslutet", "Skolan lämnar nu ut allt", "förfallit", "Kammarrätten i Stockholm", o2["overlamnad_at"])) and "{{" not in t_u
        assert ruta.find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/kammarratt-underrattad"})
        assert "underrätta kammarrätten" in _sida(c_, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal LIKE '%Underrätta också Kammarrätten i Stockholm%'") == 1
    assert _form(_klient(client, "REVISOR"), f"/api/overklaganden/{oid}/kammarratt-underrattad").status_code == 403
    assert _form(rita, f"/api/overklaganden/{oid}/kammarratt-underrattad").status_code == 200
    assert rader(db, f"SELECT kr_underrattad_at FROM overklagande WHERE id = {oid}")
    assert not _sida(rita, f"/arenden/{aid}").find(id="underratta-kammarratt")
    assert not _sida(rita, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak LIKE 'Kammarrätten är underrättad%'") == 1
    assert _form(rita, f"/api/overklaganden/{oid}/kammarratt-underrattad").status_code == 200
    hids = [h["id"] for h in _rader(db, "SELECT id FROM handling WHERE riktning = 'UPPRATTAD'")]
    assert len(hids) >= 5
    for hid in hids:
        t_up, _ = _pdf_text(db, hid)
        assert "{{" not in t_up and "}}" not in t_up, (hid, t_up[:200])


def test_epost_tradning_malnummer_och_avgift_betald_sparrar_aldrig(env):
    """P2-EXT-04 (e-posttrådning med [Begäran YYYY-NNNN], ej för elevärende) och P2-EXT-06 (målnummer + avgift betald spärrar aldrig)."""
    from diarium import intake, utlamning
    from diarium.db import connect
    from diarium.store import get_store
    client, db = env
    csrf = lambda: {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}

    # 1. P2-EXT-04: utgående [Begäran nr] och inkommande trådning -> ärendeförslag (inte blind koppling, ej för elevärende).
    logga_in(client, "ADMIN")
    bid_t = client.post("/api/begaran", data={"text": "Önskar protokoll från styrelsemöte", "kanal": "MEJL", "typ": "TF",
                                              "sokande_kontakt": "sokande@exempel.se", "onskad_form": "EPOST"}, headers=csrf()).json()["id"]
    aid_t = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid_t}")
    nr_t = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid_t}")
    conn = connect(db)
    try:
        b = dict(conn.execute("SELECT b.*, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (bid_t,)).fetchone())
        assert f"[Begäran {nr_t}]" in utlamning.svar_utkast(conn, b, None, [])["amne"]
        assert utlamning.amne_med_ref("Svar på din begäran", nr_t) == f"Svar på din begäran [Begäran {nr_t}]"
        eml = (f"From: sokande@exempel.se\r\nTo: diarium@exempelskolan.se\r\nSubject: Re: Svar på din begäran [Begäran {nr_t}]\r\n"
               f"Message-ID: <svar-trad-1@exempel.se>\r\nDate: Tue, 24 Nov 2026 10:00:00 +0100\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
               f"Tack, jag kompletterar min begäran.\r\n").encode("utf-8")
        hid = intake.ingest(conn, get_store(), eml, "svar.eml", "application/eml")
        assert conn.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
        forsl = conn.execute("SELECT arende_id, motivering FROM arende_forslag WHERE handling_id = ?", (hid,)).fetchone()
        assert forsl and forsl["arende_id"] == aid_t and f"[Begäran {nr_t}]" in (forsl["motivering"] or "")
        elev = conn.execute("SELECT arende_nr FROM arende WHERE typ = 'KRANKNING' LIMIT 1").fetchone()
        if elev:
            eml_e = f"From: utomstaende@exempel.se\r\nTo: diarium@exempelskolan.se\r\nSubject: Hej [Ärende {elev['arende_nr']}]\r\nMessage-ID: <svar-trad-elev@exempel.se>\r\n\r\nTest\r\n".encode("utf-8")
            hid_e = intake.ingest(conn, get_store(), eml_e, "elev.eml", "application/eml")
            assert conn.execute("SELECT 1 FROM arende_forslag WHERE handling_id = ?", (hid_e,)).fetchone() is None
    finally:
        conn.close()
    assert nr_t in _sida(client, f"/handlingar/{hid}").find(id="arende-forslag").get_text(" ", strip=True)
    assert client.post(f"/api/handlingar/{hid}/arende", data={"arende_nr": nr_t}, headers=csrf()).status_code == 200
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == aid_t

    # 2. P2-EXT-06: obetald avgift spärrar aldrig skicka; avgift-betald + målnummer + 403 för REVISOR.
    logga_in(client, "BESLUTSFATTARE")
    bid = rader(db, "SELECT b.id FROM begaran b JOIN begaran_handling bh ON bh.begaran_id = b.id "
                    "WHERE b.status = 'NY' AND (bh.status != 'OFFENTLIG' OR COALESCE(bh.lagrum, '') != '') ORDER BY b.id LIMIT 1")
    _sql(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'test@exempel.se' WHERE id = ?", bid)
    assert client.post(f"/api/begaran/{bid}/beslut", data={"typ": "AVSLAG", "motivering": "Sekretess enligt 23 kap. 2 § OSL",
                       "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1"}, headers=csrf()).status_code == 200
    _sql(db, "UPDATE begaran SET avgift_kr = 50.0 WHERE id = ?", bid)
    assert _sida(client, f"/begaran/{bid}").find(id="avgift-betald") and rader(db, f"SELECT avgift_betald_at FROM begaran WHERE id = {bid}") is None
    assert client.post(f"/api/begaran/{bid}/skicka", data={"text": "Här kommer beslutet. [länken läggs automatiskt in här]", "max_antal": "3"}, headers=csrf()).status_code == 200
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD"
    r_bet = client.post(f"/api/begaran/{bid}/avgift-betald", data={"betald": ["0", "1"]}, headers=csrf())
    assert r_bet.status_code == 200 and r_bet.json()["avgift_betald_at"] and rader(db, f"SELECT avgift_betald_at FROM begaran WHERE id = {bid}")

    logga_in(client, "ADMIN")
    r_ov = _overklaga(client, bid, kom_in=_dag(0), fick_del=_dag(0))
    assert r_ov.status_code == 200
    oid, ov_aid = r_ov.json()["overklagande_id"], r_ov.json()["arende_id"]
    assert client.post(f"/api/overklaganden/{oid}/malnummer", data={"malnummer": "4321-27"}, headers=csrf()).status_code == 200
    assert rader(db, f"SELECT malnummer FROM overklagande WHERE id = {oid}") == "4321-27"
    assert "4321-27" in _sida(client, f"/arenden/{ov_aid}").get_text(" ", strip=True)
    logga_in(client, "REVISOR")
    assert client.post(f"/api/overklaganden/{oid}/malnummer", data={"malnummer": "1-27"}, headers=csrf()).status_code == 403
    assert client.post(f"/api/begaran/{bid}/avgift-betald", data={"betald": "1"}, headers=csrf()).status_code == 403
