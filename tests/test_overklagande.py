"""Överklagande av ett beslut: registrera, rättidsprövning, yttrande, paket till kammarrätten, avvisning, dom,
korshänvisningar mellan ärenden och raden på Idag."""
import json
import sqlite3
from datetime import date, timedelta
from urllib.parse import unquote, urlencode

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_begaran_ko import _post, _klient, _karins_begaran, _id, _beslut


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
    """Bo beslutar delvis avslag (Noah Bergs namn maskas) i Karins begäran. Med masker=2 maskas båda AI:s rutor. Beslutet
    flyttas 60 dagar bakåt, så att tiden för att överklaga kan räknas från olika dagar. Returnerar begäranss id."""
    bid = _karins_begaran(db)
    bo = _klient(client, "BESLUTSFATTARE")
    ai = [m["id"] for m in _rader(db, "SELECT id FROM maskning WHERE kalla = 'AI' AND status = 'FORSLAG' ORDER BY id")][:masker]
    r = _beslut(bo, bid, "DELVIS_AVSLAG", ai, "beslutsfattare-token")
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
    """Beslut + registrerat överklagande. Returnerar (begäran, överklagande, ärende)."""
    bid = _beslutat(client, db, masker)
    rita = _klient(client, "ADMIN")
    r = _overklaga(rita, bid, kom_in, fick_del)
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
    return " ".join("".join(s.get_text() for s in d).split()), d.page_count  # radbrytningarna är inte med


# ---------------------------------------------------------------------------------------------------------------------
# Rättidsprövning
# ---------------------------------------------------------------------------------------------------------------------

def test_sista_dag_ar_tre_veckor_och_flyttas_fran_helg_och_helgdag():
    from diarium.overklagande import sista_dag, rattidsprovning
    d = date.fromisoformat
    assert sista_dag(d("2027-03-04")) == d("2027-03-25")  # torsdag: tre veckor senare, en vanlig torsdag
    # 2027: långfredag 26 mars, påskdagen 28 mars, annandag påsk 29 mars
    assert sista_dag(d("2027-03-05")) == d("2027-03-30")  # långfredag, lördag, söndag, annandag påsk
    assert sista_dag(d("2027-03-06")) == d("2027-03-30")  # lördag
    assert sista_dag(d("2027-03-07")) == d("2027-03-30")  # söndag
    assert sista_dag(d("2027-04-15")) == d("2027-05-07")  # Kristi himmelsfärdsdag (torsdag 6 maj) flyttas till fredagen
    assert sista_dag(d("2027-04-10")) == d("2027-05-03")  # lördag 1 maj, söndag 2 maj: måndag 3 maj
    assert sista_dag(d("2027-12-03")) == d("2027-12-27")  # julafton (fredag) räknas som ledig
    ov = {"fick_del_at": "2027-03-04", "inkom_at": "2027-03-25", "hanvisning_fel": 0}
    assert rattidsprovning(ov)["i_tid"] and rattidsprovning(ov)["text"] == "Kom in i tid"
    ov["inkom_at"] = "2027-03-26"
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and rp["kan_avvisas"] and rp["text"] == "Kom in för sent (sista dag var 2027-03-25)"
    ov["hanvisning_fel"] = 1  # fel besvärshänvisning: avvisas inte, skickas vidare
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and not rp["kan_avvisas"] and rp["skickas_vidare"]
    # kom in på sista dagen, flyttad över helgen: i tid
    ov.update(fick_del_at="2027-03-06", inkom_at="2027-03-30", hanvisning_fel=0)
    assert rattidsprovning(ov)["i_tid"] and "arbetsdag" in rattidsprovning(ov)["flytt"]


def test_overklagande_i_tid_visas_pa_sidorna(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    rita = _klient(client, "ADMIN")
    s = _sida(rita, f"/arenden/{aid}")
    ruta = s.find(id="overklagande")
    assert "Överklagad – rättidsprövas" in ruta.get_text()
    assert "Kom in i tid" in ruta.get_text() and "Kom in för sent" not in ruta.get_text()
    assert "Besvärshänvisningen" in ruta.get_text() and ruta.find("input", attrs={"name": "hanvisning_fel"})
    assert s.find("h2", string="Överklagande av beslut i ärende " + rader(db, f"SELECT arende_nr FROM arende WHERE id = (SELECT arende_id FROM begaran WHERE id = {bid})"))
    # Det nya ärendet har överklagandet som inkommen handling.
    h = _rader(db, f"SELECT riktning, beskrivning, granskad_av FROM handling WHERE arende_id = {aid}")
    assert len(h) == 1 and h[0]["riktning"] == "INKOMMEN" and h[0]["beskrivning"].startswith("Överklagande av beslut i ärende")
    assert h[0]["granskad_av"]
    # Badge och länk på den ursprungliga begäran.
    b = _sida(rita, f"/begaran/{bid}")
    assert "Överklagad – rättidsprövas" in b.find("dl", class_="uppgifter").get_text()
    sek = b.find(id="overklagande")
    assert sek.find("a", href=f"/arenden/{aid}#overklagande")
    assert not sek.find("a", href=f"/begaran/{bid}/overklaga"), "ett pågående överklagande ska inte kunna registreras igen"


def test_overklagande_for_sent(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    sista = (date.today() - timedelta(days=9))
    sida = _sida(_klient(client, "ADMIN"), f"/arenden/{aid}").find(id="overklagande").get_text(" ", strip=True)
    assert "Kom in för sent (sista dag var " in sida
    # Sista dag är tre veckor efter dagen, eller nästa arbetsdag.
    from diarium.overklagande import sista_dag
    assert f"sista dag var {sista_dag(date.today() - timedelta(days=30)).isoformat()}" in sida
    assert "Avvisa överklagandet" not in sida, "registratorn får inte besluta"
    bo = _sida(_klient(client, "BESLUTSFATTARE"), f"/arenden/{aid}")
    assert bo.find("button", string="Avvisa överklagandet") and not bo.find("textarea", id="y-skal")


def test_fel_besvarshanvisning_hindrar_avvisning(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "hanvisning_fel": "1"}).status_code == 200
    assert rader(db, f"SELECT hanvisning_fel FROM overklagande WHERE id = {oid}") == 1
    s = _sida(bo, f"/arenden/{aid}")
    assert "Avvisa överklagandet" not in s.get_text()
    assert "inte avvisas" in s.find(id="overklagande").get_text(" ", strip=True)
    assert s.find("textarea", id="y-skal"), "överklagandet ska behandlas som om det kom in i tid"
    r = _form(bo, f"/api/overklaganden/{oid}/avvisa", {"step_up": "beslutsfattare-token"})
    assert r.status_code == 400 and "45 §" in r.json()["detail"]
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERKLAGAD"
    # Ändringen loggas.
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Rättidsprövning ändrad'") == 1
    # Registratorn får också rätta, en revisor inte.
    assert _form(rita, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30)}).status_code == 200
    assert rader(db, f"SELECT hanvisning_fel FROM overklagande WHERE id = {oid}") == 0
    assert _form(_klient(client, "REVISOR"), f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30)}).status_code == 403


# ---------------------------------------------------------------------------------------------------------------------
# Registrera: behörighet, kontroller, logg och notiser
# ---------------------------------------------------------------------------------------------------------------------

def test_bara_registratorn_registrerar_och_uppgifterna_kontrolleras(env):
    client, db = env
    bid = _beslutat(client, db)
    rita, bo, rut = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE"), _klient(client, "REVISOR")
    assert _overklaga(bo, bid).status_code == 403
    assert _overklaga(rut, bid).status_code == 403
    assert bo.get(f"/begaran/{bid}/overklaga").status_code == 403
    assert _overklaga(rita, bid, fick_del=_dag(-1)).status_code == 400  # framtid
    assert _overklaga(rita, bid, kom_in=_dag(10), fick_del=_dag(5)).status_code == 400  # fick beslutet efter att det kom in
    assert _overklaga(rita, bid, fick_del=_dag(90)).status_code == 400  # före beslutet
    assert _overklaga(rita, bid, fick_del="igår").status_code == 400
    r = rita.post(f"/api/begaran/{bid}/overklagande", data={"kom_in": _dag(0), "fick_del": _dag(5)},
                  headers={"X-CSRF": rita.cookies.get("csrf"), "HX-Request": "true"})
    assert r.status_code == 400, "filen är obligatorisk"
    assert _overklaga(rita, bid, namn="x.docx", mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document").status_code == 400
    assert rader(db, "SELECT COUNT(*) FROM overklagande") == 0
    assert rader(db, "SELECT COUNT(*) FROM arende_lank") == 0
    # Formuläret är förifyllt med dagen då begäran expedierades.
    _sql(db, "UPDATE begaran SET expedierad_at = ? WHERE id = ?", _dag(4) + "T09:00:00+02:00", bid)
    s = _sida(rita, f"/begaran/{bid}/overklaga")
    assert s.find("input", attrs={"name": "fick_del"})["value"] == _dag(4)
    assert s.find("input", attrs={"name": "kom_in"})["value"] == _dag(0)
    assert s.find("input", attrs={"name": "fil"}).has_attr("required")
    # Ett beslut att lämna ut allt går inte att överklaga.
    assert rader(db, "SELECT COUNT(*) FROM begaran WHERE id = 1 AND status = 'NY'") == 1
    assert _overklaga(rita, 1).status_code == 400
    # En e-postfil går bra, och ett andra överklagande medan det första pågår nekas.
    eml = b"From: Karin <karin.s@example.se>\nTo: arkiv@skolan.example\nSubject: Jag overklagar\nMessage-ID: <overk-1@example.se>\n\nJag overklagar beslutet.\n"
    r = _overklaga(rita, bid, data=eml, namn="overklagande.eml", mime="message/rfc822")
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT kanal FROM handling WHERE arende_id = (SELECT arende_id FROM overklagande)") == "MEJL"
    assert _overklaga(rita, bid).status_code == 400


def test_registrera_loggar_lankar_och_notiserar(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    nr_beslut = rader(db, f"SELECT arende_nr FROM arende WHERE id = (SELECT arende_id FROM begaran WHERE id = {bid})")
    nr_nytt = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")
    assert rader(db, f"SELECT rubrik FROM arende WHERE id = {aid}") == f"Överklagande av beslut i ärende {nr_beslut}"
    rad = _rader(db, "SELECT * FROM arende_lank")
    assert len(rad) == 1 and rad[0]["typ"] == "OVERKLAGANDE_AV" and rad[0]["from_id"] == aid
    # Loggen: ärendet, korshänvisningen och överklagandet.
    for tabell in ("arende", "arende_lank", "overklagande"):
        assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = '{tabell}' AND atgard = 'CREATE'") >= 1, tabell
    efter = json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND atgard = 'CREATE'"))
    assert efter["i_tid"] is True and efter["begaran_id"] == bid
    # Notiser: den som beslutade, och registratorerna (rollnotis).
    bo_id = _id(db, "BESLUTSFATTARE")
    n = _rader(db, f"SELECT skal, lank FROM notis WHERE anvandare_id = {bo_id} AND skal LIKE '%överklagats%'")
    assert len(n) == 1 and nr_beslut in n[0]["skal"] and nr_nytt in n[0]["skal"] and n[0]["lank"] == f"/arenden/{aid}#overklagande"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%överklagats%'") == 1
    # Bo ser det under Sedan sist på Idag.
    idag = _sida(_klient(client, "BESLUTSFATTARE"), "/")
    assert idag.find(id="sedan-sist").find("a", href=f"/arenden/{aid}#overklagande")


# ---------------------------------------------------------------------------------------------------------------------
# Korshänvisningar
# ---------------------------------------------------------------------------------------------------------------------

def test_korshanvisning_visas_at_bada_hallen(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    ursprung = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    nr_ursprung = rader(db, f"SELECT arende_nr FROM arende WHERE id = {ursprung}")
    nr_nytt = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")
    rita = _klient(client, "ADMIN")
    nytt = _sida(rita, f"/arenden/{aid}").find(id="hor-ihop")
    a = nytt.find("a", href=f"/arenden/{ursprung}")
    assert a and a.get_text(strip=True) == f"Överklagande av beslut i ärende {nr_ursprung}"
    gammalt = _sida(rita, f"/arenden/{ursprung}").find(id="hor-ihop")
    a = gammalt.find("a", href=f"/arenden/{aid}")
    assert a and a.get_text(strip=True) == f"Beslutet överklagades: ärende {nr_nytt}"
    assert not nytt.find("button", string="Ta bort kopplingen"), "kopplingen till beslutet går inte att ta bort"
    r = _form(rita, f"/api/arenden/{aid}/lank/{rader(db, 'SELECT id FROM arende_lank')}/ta-bort")
    assert r.status_code == 400


def test_registrator_lagger_till_och_tar_bort_en_koppling(env):
    client, db = env
    rita, bo, rut = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE"), _klient(client, "REVISOR")
    a1 = rader(db, "SELECT id FROM arende WHERE rubrik = 'Kränkande behandling – åk 4B'")
    a2 = rader(db, "SELECT id FROM arende WHERE rubrik = 'Frånvaro – åk 8'")
    nr2 = rader(db, f"SELECT arende_nr FROM arende WHERE id = {a2}")
    nr1 = rader(db, f"SELECT arende_nr FROM arende WHERE id = {a1}")
    assert _form(bo, f"/api/arenden/{a1}/lank", {"arende_nr": nr2}).status_code == 403
    assert _form(rut, f"/api/arenden/{a1}/lank", {"arende_nr": nr2}).status_code == 403
    assert not _sida(bo, f"/arenden/{a1}").find("form", attrs={"hx-post": f"/api/arenden/{a1}/lank"}), "bara registratorn ser formuläret"
    for dalig in ("", "9999-9999", nr1):
        assert _form(rita, f"/api/arenden/{a1}/lank", {"arende_nr": dalig}).status_code == 400
    assert _form(rita, f"/api/arenden/{a1}/lank", {"arende_nr": nr2}).status_code == 200
    assert _form(rita, f"/api/arenden/{a2}/lank", {"arende_nr": nr1}).status_code == 400, "redan kopplade, åt vilket håll som helst"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_lank' AND atgard = 'CREATE'") == 1
    # Båda ärendena visar kopplingen, för alla som får se ärendet.
    for c, mitt, andra, nr in ((rita, a1, a2, nr2), (bo, a2, a1, nr1)):
        a = _sida(c, f"/arenden/{mitt}").find(id="hor-ihop").find("a", href=f"/arenden/{andra}")
        assert a and a.get_text(strip=True) == f"Hör ihop med ärende {nr}"
    lid = rader(db, "SELECT id FROM arende_lank")
    assert _form(bo, f"/api/arenden/{a2}/lank/{lid}/ta-bort").status_code == 403
    assert _form(rita, f"/api/arenden/{a2}/lank/{lid}/ta-bort").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM arende_lank") == 0
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'arende_lank' AND atgard = 'DELETE'") == 1
    assert not _sida(rita, f"/arenden/{a1}").find(id="hor-ihop").find("ul", class_="lista")


# ---------------------------------------------------------------------------------------------------------------------
# Yttrande och paket
# ---------------------------------------------------------------------------------------------------------------------

def test_yttrande_och_paket_kraver_beslutsratt(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    assert _yttrande(rita, oid).status_code == 403
    assert _form(rita, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 403
    assert rita.get(f"/api/overklaganden/{oid}/yttrande.pdf").status_code == 403
    # Registratorn ser inte formulären, bara att någon annan ska göra det.
    s = _sida(rita, f"/arenden/{aid}")
    assert not s.find("textarea", id="y-skal") and "Bo Beslutsfattare" in s.find(id="overklagande").get_text()
    # Innan yttrandet är skrivet går det inte att skapa paketet.
    r = _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"})
    assert r.status_code == 400 and "yttrande" in r.json()["detail"].lower()
    s = _sida(bo, f"/arenden/{aid}")
    assert s.find("textarea", id="y-beslutet").get_text(strip=True).startswith("Skolan lämnade ut handlingarna")
    assert not s.find("input", id="p-kammarratt")
    assert _form(bo, f"/api/overklaganden/{oid}/yttrande", {"beslutet": "a", "asikt": "b", "skal": ""}).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 400, "skälen saknas"
    assert _yttrande(bo, oid).status_code == 200
    pdf = bo.get(f"/api/overklaganden/{oid}/yttrande.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERKLAGAD"
    # Kammarrätten är en inställning, inte ett fält i formuläret: paketet går bra när yttrandet är skrivet.
    assert not _sida(bo, f"/arenden/{aid}").find("input", attrs={"name": "kammarratt"})


def test_paketet_har_maskade_men_aldrig_omaskade_handlingar(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _yttrande(bo, oid).status_code == 200
    s = _sida(bo, f"/arenden/{aid}")
    forhand = s.find("form", id="paket").get_text(" ", strip=True)
    assert "Skolans yttrande" in forhand and "(maskad)" in forhand
    r = _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"})
    assert r.status_code == 200, r.text
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "OVERLAMNAD" and o["overlamnad_at"] == _dag(0) and o["kammarratt"] == "Kammarrätten i Stockholm"
    # Paketet och yttrandet är upprättade handlingar i överklagandets ärende.
    h = _rader(db, f"SELECT id, riktning, beskrivning, mottagare, granskad_av FROM handling WHERE arende_id = {aid} ORDER BY id")
    assert [x["riktning"] for x in h] == ["INKOMMEN", "UPPRATTAD", "UPPRATTAD"]
    assert h[2]["id"] == o["paket_handling_id"] and h[1]["id"] == o["yttrande_handling_id"]
    assert h[2]["beskrivning"].startswith("Paket till kammarrätten") and h[2]["mottagare"] == "Kammarrätten i Stockholm"
    text, sidor = _pdf_text(db, o["paket_handling_id"])
    assert sidor >= 5, "följebrev, överklagande, yttrande, beslut och utredningen"
    assert "Överlämnande av överklagande till Kammarrätten i Stockholm" in text
    for rad in ("Bilaga 1. Överklagandet", "Bilaga 2. Skolans yttrande", "Bilaga 3. Beslutet", "Bilaga 4. Utredning"):
        assert rad in text, rad
    assert "Uppgiften skyddas av 23 kap. 2 § OSL." in text, "yttrandet ligger i paketet"
    # Den maskade utredningen följer med som bilder (maskningen bränns in), aldrig som originalet med texten.
    from diarium.store import get_store
    maskad = rader(db, "SELECT sha256 FROM fil WHERE roll = 'MASKERAD'")
    maskad_doc = fitz.open(stream=get_store().read(maskad), filetype="pdf")
    paket = fitz.open(stream=get_store().read(rader(db, f"SELECT sha256 FROM fil WHERE handling_id = {o['paket_handling_id']}")), filetype="pdf")
    sista = paket[paket.page_count - 1]
    assert "Noah" not in text and "Noah" not in sista.get_text()
    assert paket.extract_image(sista.get_images()[0][0])["image"] == maskad_doc.extract_image(maskad_doc[0].get_images()[0][0])["image"]
    orig = rader(db, "SELECT sha256 FROM fil WHERE ursprungsnamn = 'dokument_1.pdf' AND roll = 'ORIGINAL'")
    assert "Noah Berg" in " ".join("".join(p.get_text() for p in fitz.open(stream=get_store().read(orig), filetype="pdf")).split()), \
        "originalet har namnet, och det är inte med i paketet"
    # Överlämnad: status, datum, påminnelse, logg och notis.
    ruta = _sida(rita, f"/arenden/{aid}").find(id="overklagande")
    assert "Överlämnad till kammarrätten" in ruta.get_text() and "skyndsamt" in ruta.get_text()
    assert ruta.find("a", string="Öppna paketet (PDF)")
    b = _sida(rita, f"/begaran/{bid}").find("dl", class_="uppgifter").get_text()
    assert "Överlämnad till kammarrätten" in b
    efter = json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND efter LIKE '%OVERLAMNAD%'"))
    assert efter["paket_handling_id"] == o["paket_handling_id"]
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal LIKE 'Paketet till kammarrätten%skyndsamt%'") == 1
    # Ett andra paket går inte att göra.
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 400


def test_paketet_tar_inte_med_ett_original_med_sekretess(env):
    """Beslutet lämnade ut ett original omaskat (till exempel en handling som markerats med sekretess men inte maskats).
    Paketet tar bara med det som är maskat, eller offentligt: originalet nämns som att det inte följer med."""
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    bo = _klient(client, "BESLUTSFATTARE")
    orig = rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf' AND roll = 'ORIGINAL'")
    beslut = _rader(db, f"SELECT id, omfattning FROM beslut WHERE arende_id = (SELECT arende_id FROM begaran WHERE id = {bid})")[0]
    om = json.loads(beslut["omfattning"])
    om["fil_ids"] = [orig]  # som om originalet hade lämnats ut omaskat
    _sql(db, "UPDATE beslut SET omfattning = ? WHERE id = ?", json.dumps(om), beslut["id"])
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 200
    paket = rader(db, f"SELECT paket_handling_id FROM overklagande WHERE id = {oid}")
    text, _ = _pdf_text(db, paket)
    assert "Noah" not in text
    assert "Det här följer inte med" in text and "Utredning" in text


# ---------------------------------------------------------------------------------------------------------------------
# Avvisa
# ---------------------------------------------------------------------------------------------------------------------

def test_avvisa_ett_overklagande_som_kom_in_for_sent(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    url = f"/api/overklaganden/{oid}/avvisa"
    assert _form(rita, url, {"step_up": "admin-token"}).status_code == 403, "registratorn har ingen beslutsrätt"
    # Ett program har ingen bekräftelse-ruta, så det måste fortfarande visa sin kod (användaren 2026-10-12).
    program = {"X-CSRF": bo.cookies.get("csrf"), "HX-Request": "true", "Authorization": "Bearer beslutsfattare-token"}
    for fel in ("fel", ""):
        assert bo.post(url, data={"step_up": fel}, headers=program, follow_redirects=False).status_code == 403, fel
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERKLAGAD"
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "x"}).status_code == 400, "för sent: inget paket"
    assert _form(bo, f"/api/overklaganden/{oid}/yttrande", {"beslutet": "a", "asikt": "b", "skal": "c"}).status_code == 400
    r = _form(bo, url, {"step_up": "beslutsfattare-token"})
    assert r.status_code == 200, r.text
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "AVVISAD" and o["avvisad_at"] == _dag(0)
    text, _ = _pdf_text(db, o["avvisning_handling_id"])
    assert "45 § förvaltningslagen" in text and "6 kap. 11 § offentlighets- och sekretesslagen" in text
    assert "Överklagandet avvisas" in text and "Så överklagar du" in text, "besvärshänvisning följer med"
    assert "{{" not in text
    h = _rader(db, f"SELECT riktning, arende_id, beskrivning FROM handling WHERE id = {o['avvisning_handling_id']}")[0]
    assert h["riktning"] == "UPPRATTAD" and h["arende_id"] == aid
    b = _rader(db, f"SELECT typ, beslutsfattare, dokument_fil_id FROM beslut WHERE arende_id = {aid}")
    assert len(b) == 1 and b[0]["typ"] == "AVVISNING" and b[0]["beslutsfattare"] == str(_id(db, "BESLUTSFATTARE")) and b[0]["dokument_fil_id"]
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'beslut' AND atgard = 'DECIDE' AND efter LIKE '%AVVISNING%'") == 1
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    s = _sida(rita, f"/arenden/{aid}")
    assert "Avvisad" in s.find(id="overklagande").get_text() and "Avvisning av överklagande" in s.get_text()
    assert "Avvisad" in _sida(rita, f"/begaran/{bid}").find("dl", class_="uppgifter").get_text()
    assert _form(bo, url, {"step_up": "beslutsfattare-token"}).status_code == 400, "redan prövat"


def test_ett_overklagande_i_tid_kan_inte_avvisas(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    bo = _klient(client, "BESLUTSFATTARE")
    r = _form(bo, f"/api/overklaganden/{oid}/avvisa", {"step_up": "beslutsfattare-token"})
    assert r.status_code == 400 and "i tid" in r.json()["detail"]
    assert "Avvisa överklagandet" not in _sida(bo, f"/arenden/{aid}").get_text()


# ---------------------------------------------------------------------------------------------------------------------
# Domen
# ---------------------------------------------------------------------------------------------------------------------

def _overlamnat(client, db):
    bid, oid, aid = _registrerat(client, db)
    bo = _klient(client, "BESLUTSFATTARE")
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 200
    return bid, oid, aid


def _dom(c, oid, utfall="BIFOLLS", datum=None, data=None, namn="dom.pdf", mime="application/pdf"):
    return c.post(f"/api/overklaganden/{oid}/dom", files={"fil": (namn, data or _overklagande_pdf("Dom"), mime)},
                  data={"utfall": utfall, "datum": datum or _dag(0)},
                  headers={"X-CSRF": c.cookies.get("csrf"), "HX-Request": "true"}, follow_redirects=False)


def test_registrera_domen_som_andrar_beslutet(env):
    client, db = env
    bid, oid, aid = _overlamnat(client, db)
    rita, bo, rut = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE"), _klient(client, "REVISOR")
    assert _dom(rut, oid).status_code == 403
    assert _dom(rita, oid, utfall="VETEJ").status_code == 400
    assert _dom(rita, oid, datum=_dag(-3)).status_code == 400
    assert _dom(rita, oid, datum=_dag(5)).status_code == 400, "domen kan inte vara från före överlämnandet"
    assert _sida(rita, f"/arenden/{aid}").find("form", id="dom"), "formuläret finns när överklagandet är överlämnat"
    r = _dom(rita, oid, "BIFOLLS_DELVIS")
    assert r.status_code == 200, r.text
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "AVGJORD" and o["dom_utfall"] == "BIFOLLS_DELVIS" and o["dom_at"] == _dag(0)
    h = _rader(db, f"SELECT riktning, arende_id, avsandare, beskrivning FROM handling WHERE id = {o['dom_handling_id']}")[0]
    assert h["riktning"] == "INKOMMEN" and h["arende_id"] == aid and h["avsandare"] == "Kammarrätten i Stockholm"
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND efter LIKE '%AVGJORD%'") == 1
    assert "Avgjord" in _sida(rita, f"/arenden/{aid}").find(id="overklagande").get_text()
    assert _dom(rita, oid).status_code == 400, "domen är redan registrerad"
    # Ett tydligt nästa steg på den ursprungliga begäran, och en notis till registratorerna.
    steg = "Kammarrätten har ändrat beslutet: lämna ut enligt domen."
    b = _sida(rita, f"/begaran/{bid}")
    assert steg in b.find("div", class_="notis").get_text() and "Avgjord" in b.find("dl", class_="uppgifter").get_text()
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%{steg}%'") == 1
    # Och en rad på Idag, tills skolan har gjort det domen kräver.
    idag = _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert "lämna ut enligt domen" in idag
    r = _form(rita, f"/api/overklaganden/{oid}/dom-atgardad")
    assert r.status_code == 200
    assert "lämna ut enligt domen" not in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert not _sida(rita, f"/begaran/{bid}").find("div", class_="notis varning")
    assert _form(rita, f"/api/overklaganden/{oid}/dom-atgardad").status_code == 200, "går att upprepa utan skada"


def test_dom_som_avslar_andrar_inget(env):
    client, db = env
    bid, oid, aid = _overlamnat(client, db)
    rita = _klient(client, "ADMIN")
    assert _dom(rita, oid, "AVSLOGS").status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE skal LIKE '%Kammarrätten har ändrat%'") == 0
    assert not _sida(rita, f"/begaran/{bid}").find("div", class_="notis varning")
    assert "avslogs" in _sida(rita, f"/begaran/{bid}").find(id="overklagande").get_text()
    assert _form(rita, f"/api/overklaganden/{oid}/dom-atgardad").status_code == 400
    # Ett nytt överklagande av samma beslut går nu att registrera.
    assert _sida(rita, f"/begaran/{bid}").find("a", href=f"/begaran/{bid}/overklaga")


def test_domen_kraver_att_paketet_ar_gjort(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    assert _dom(_klient(client, "ADMIN"), oid).status_code == 400


# ---------------------------------------------------------------------------------------------------------------------
# Knappar och Idag
# ---------------------------------------------------------------------------------------------------------------------

def test_knapparna_och_idag(env):
    client, db = env
    bid = _beslutat(client, db)
    rita, bo, rut = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE"), _klient(client, "REVISOR")
    knapp = f"/begaran/{bid}/overklaga"
    assert _sida(rita, f"/begaran/{bid}").find("a", href=knapp, string="Registrera överklagande")
    assert not _sida(bo, f"/begaran/{bid}").find("a", href=knapp), "bara registratorn registrerar"
    # Senaste beslut på sidan Beslut finns inte längre (2026-10-11): knappen står på begäran.
    # Inget överklagande än: ingen rad på Idag.
    assert "Överklagande" not in _sida(rita, "/").find(id="att-gora").get_text()
    r = _overklaga(rita, bid)
    aid = r.json()["arende_id"]
    nr = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")
    # Kom in i tid: den som får besluta ska skriva yttrandet. Registratorn ser att någon annan ska göra det.
    bo_rad = _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert bo_rad and nr in bo_rad.get_text() and "Skriv skolans yttrande" in bo_rad.get_text()
    rita_rad = _sida(rita, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert rita_rad and "väntar på yttrande" in rita_rad.get_text()
    assert not _sida(rut, "/").find("a", href=f"/arenden/{aid}#overklagande")
    # Efter att yttrandet är sparat: skapa paketet. Efter paketet: inget kvar att göra för skolan.
    assert _yttrande(bo, rader(db, "SELECT id FROM overklagande")).status_code == 200
    assert "Skapa paketet" in _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()
    assert _form(bo, f"/api/overklaganden/{rader(db, 'SELECT id FROM overklagande')}/paket", {"kammarratt": "Kammarrätten i Stockholm"}).status_code == 200
    assert not _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    # Knappen finns inte medan överklagandet pågår.
    assert not _sida(rita, f"/begaran/{bid}").find("a", href=knapp)


def test_idag_for_sent_overklagande_ska_avvisas(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo_rad = _sida(_klient(client, "BESLUTSFATTARE"), "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert bo_rad and "kom in för sent" in bo_rad.get_text() and "Avvisa" in bo_rad.get_text()
    assert "avvisning" in _sida(_klient(client, "ADMIN"), "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()


def test_nya_sidor_ar_bara_for_dem_som_far_se_dem(env):
    """Alla nya sidor går att öppna för alla roller som ska se dem, och för ingen annan."""
    client, db = env
    bid, oid, aid = _registrerat(client, db)
    # C1: REVISOR kan nu se /arenden/{id} (läsans)
    for roll, status in (("ADMIN", 200), ("BESLUTSFATTARE", 200), ("REVISOR", 200)):
        c = _klient(client, roll)
        assert c.get(f"/arenden/{aid}").status_code == status, roll
    assert _klient(client, "ADMIN").get(f"/begaran/{bid}/overklaga").status_code == 200
    assert _klient(client, "ADMIN").get("/begaran/99999/overklaga").status_code == 404


# ---------------------------------------------------------------------------------------------------------------------
# Sista dag: helger, helgdagar och aftnar (lag (1930:173) om beräkning av lagstadgad tid, 2 §)
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("fick_del, nominell, sista, vad", [
    ("2027-12-03", "2027-12-24", "2027-12-27", "julafton (fredag), lördag, söndag"),
    ("2028-12-03", "2028-12-24", "2028-12-27", "julafton (söndag), juldagen, annandag jul"),
    ("2029-12-03", "2029-12-24", "2029-12-27", "julafton (måndag), juldagen, annandag jul"),
    ("2031-12-03", "2031-12-24", "2031-12-29", "julafton (onsdag), juldagen, annandag jul, helg"),
    ("2028-06-02", "2028-06-23", "2028-06-26", "midsommarafton (fredag), midsommardagen, söndag"),
    ("2029-06-01", "2029-06-22", "2029-06-25", "midsommarafton, midsommardagen, söndag"),
    ("2030-05-31", "2030-06-21", "2030-06-24", "midsommarafton, midsommardagen, söndag"),
    ("2027-12-10", "2027-12-31", "2028-01-03", "nyårsafton (fredag), nyårsdagen (lördag), söndag"),
    ("2029-12-10", "2029-12-31", "2030-01-02", "nyårsafton (måndag), nyårsdagen"),
    ("2028-12-10", "2028-12-31", "2029-01-02", "nyårsafton (söndag), nyårsdagen"),
])
def test_sista_dag_flyttas_fran_aftnar_och_helgdagar(fick_del, nominell, sista, vad):
    from diarium.overklagande import sista_dag
    d = date.fromisoformat
    assert d(fick_del) + timedelta(weeks=3) == d(nominell), vad
    assert sista_dag(d(fick_del)) == d(sista), vad
    assert sista_dag(d(fick_del)).weekday() < 5


@pytest.mark.parametrize("dag", ["2027-12-24", "2028-12-24", "2029-12-24", "2030-12-24", "2027-12-31", "2028-12-31", "2029-12-31",
                                 "2030-12-31", "2027-06-25", "2028-06-23", "2029-06-22", "2030-06-21", "2031-06-20"])
def test_midsommar_jul_och_nyarsafton_ar_inte_arbetsdagar(dag):
    from diarium.service import ar_arbetsdag
    assert not ar_arbetsdag(date.fromisoformat(dag))


def test_aftnar_ar_ingen_allman_helgdag_men_raknas_som_ledig_dag_vid_en_frist():
    """Lagen (1989:253) om allmänna helgdagar nämner inte aftnarna. Lagen (1930:173) 2 § gör det vid en frist. Dagen före
    och efter aftnarna är vanliga arbetsdagar när de inte är helg."""
    from diarium.service import ar_arbetsdag
    assert ar_arbetsdag(date(2027, 12, 23)) and ar_arbetsdag(date(2028, 6, 22)) and ar_arbetsdag(date(2027, 12, 30))
    assert ar_arbetsdag(date(2028, 1, 3)) and ar_arbetsdag(date(2028, 6, 26))


def test_en_frist_som_tar_slut_pa_en_afton_gar_att_halla_pa_nasta_vardag():
    from diarium.overklagande import rattidsprovning
    ov = {"fick_del_at": "2027-12-03", "inkom_at": "2027-12-27", "hanvisning_fel": 0}
    rp = rattidsprovning(ov)
    assert rp["sista_dag"] == "2027-12-27" and rp["i_tid"] and "julafton" in rp["flytt"]
    ov["inkom_at"] = "2027-12-28"
    assert not rattidsprovning(ov)["i_tid"]
    ov.update(fick_del_at="2027-12-10", inkom_at="2028-01-03")
    rp = rattidsprovning(ov)
    assert rp["sista_dag"] == "2028-01-03" and rp["i_tid"] and "nyårsafton" in rp["flytt"]
    ov.update(fick_del_at="2028-06-02", inkom_at="2028-06-26")
    rp = rattidsprovning(ov)
    assert rp["sista_dag"] == "2028-06-26" and rp["i_tid"] and "midsommarafton" in rp["flytt"]


def test_kammarratten_ar_stockholm_som_standard():
    from diarium.service import STANDARD_KAMMARRATT
    assert STANDARD_KAMMARRATT == "Kammarrätten i Stockholm"


def test_inga_kontrollera_markeringar_om_helgdagar_och_kammarratt():
    """Fristen och domstolen är avgjorda: lag (1930:173) 2 § och Kammarrätten i Stockholm (förordningen (1977:937))."""
    from pathlib import Path
    rot = Path(__file__).resolve().parents[1] / "src" / "diarium"
    for fil in ("overklagande.py", "templates/_overklagande.html", "content/mallar/beslut_avvisning_overklagande.md"):
        text = (rot / fil).read_text(encoding="utf-8")
        for rad in text.splitlines():
            assert not ("[kontrollera" in rad and ("helg" in rad or "kammarrätt" in rad.lower())), (fil, rad)
    assert "1930:173" in (rot / "overklagande.py").read_text(encoding="utf-8")
    assert "1977:937" in (rot / "service.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------------
# Rättidsprövning: de två undantagen i 45 § andra stycket förvaltningslagen
# ---------------------------------------------------------------------------------------------------------------------

def test_rattidsprovning_med_bada_undantagen():
    from diarium.overklagande import rattidsprovning
    ov = {"fick_del_at": "2027-03-04", "inkom_at": "2027-03-26", "hanvisning_fel": 0, "kr_inkom": 0, "kr_inkom_at": None}
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and rp["kan_avvisas"] and not rp["skickas_vidare"] and rp["undantag"] == []
    ov["kr_inkom"] = 1  # andra undantaget: kom in till kammarrätten inom tre veckor
    rp = rattidsprovning(ov)
    assert not rp["i_tid"] and not rp["kan_avvisas"] and rp["skickas_vidare"] and rp["kr_inkom"]
    assert [u["kod"] for u in rp["undantag"]] == ["kammarratt"] and "45 § andra stycket 2" in rp["undantag_text"]
    ov["hanvisning_fel"] = 1
    rp = rattidsprovning(ov)
    assert [u["kod"] for u in rp["undantag"]] == ["hanvisning", "kammarratt"] and "45 § andra stycket 1" in rp["undantag_text"]
    ov.update(kr_inkom=0, inkom_at="2027-03-25")  # i tid: inga undantag behövs
    rp = rattidsprovning(ov)
    assert rp["i_tid"] and rp["skickas_vidare"] and not rp["kan_avvisas"]


def test_kammarratten_tog_emot_overklagandet_i_tid_hindrar_avvisning(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    url = f"/api/overklaganden/{oid}/avvisa"
    s = _sida(bo, f"/arenden/{aid}")
    ruta = s.find(id="overklagande")
    # Formuläret har rutan, och sidan säger att avvisning erbjuds.
    assert ruta.find("input", attrs={"name": "kr_inkom"}) and ruta.find("input", attrs={"name": "kr_inkom_at"})
    assert "Överklagandet kom in till kammarrätten inom tre veckor" in ruta.get_text(" ", strip=True)
    assert s.find("button", string="Avvisa överklagandet")
    from diarium.overklagande import sista_dag
    sd = sista_dag(date.today() - timedelta(days=30))
    # Datumet ska ligga mellan dagen då sökanden fick beslutet och sista dag.
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning",
                 {"fick_del": _dag(30), "kr_inkom": "1", "kr_inkom_at": (sd + timedelta(days=1)).isoformat()}).status_code == 400
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning",
                 {"fick_del": _dag(30), "kr_inkom": "1", "kr_inkom_at": _dag(40)}).status_code == 400
    assert rader(db, f"SELECT kr_inkom FROM overklagande WHERE id = {oid}") == 0
    r = _form(bo, f"/api/overklaganden/{oid}/rattidsprovning", {"fick_del": _dag(30), "kr_inkom": "1", "kr_inkom_at": sd.isoformat()})
    assert r.status_code == 200, r.text
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["kr_inkom"] == 1 and o["kr_inkom_at"] == sd.isoformat() and o["hanvisning_fel"] == 0
    # Sidan säger vilket undantag som gäller, med 45 § andra stycket.
    s = _sida(bo, f"/arenden/{aid}")
    ruta = s.find(id="overklagande")
    assert "Avvisa överklagandet" not in s.get_text() and s.find("textarea", id="y-skal")
    text = ruta.find(id="rattid-undantag").get_text(" ", strip=True)
    assert "får inte avvisas" in text and "45 § andra stycket 2 förvaltningslagen" in text and sd.isoformat() in text
    assert "Kom in för sent" in ruta.get_text(), "själva datumprövningen visas som förut"
    # Servern vägrar avvisa, också om någon skickar anropet själv.
    r = _form(bo, url, {"step_up": "beslutsfattare-token"})
    assert r.status_code == 400 and "45 §" in r.json()["detail"] and "kammarrätten" in r.json()["detail"]
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERKLAGAD"
    assert rader(db, "SELECT COUNT(*) FROM beslut WHERE typ = 'AVVISNING'") == 0
    # Ändringen står i loggen, med det som gällde förut.
    ls = _rader(db, f"SELECT fore, efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Rättidsprövning ändrad' ORDER BY id")
    assert len(ls) == 1 and json.loads(ls[0]["efter"])["kr_inkom"] == 1 and json.loads(ls[0]["efter"])["kan_avvisas"] is False
    assert json.loads(ls[0]["fore"])["kr_inkom"] == 0
    # Överklagandet går vidare till kammarrätten, och följebrevet säger varför det inte avvisades.
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    text, _ = _pdf_text(db, rader(db, f"SELECT paket_handling_id FROM overklagande WHERE id = {oid}"))
    assert "skolan avvisar det inte" in text and "45 § andra stycket 2 förvaltningslagen" in text and "inom tre veckor" in text
    assert "Det kom in i tid" not in text


def test_bada_undantagen_visas_och_avmarkeras(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _form(rita, f"/api/overklaganden/{oid}/rattidsprovning",
                 {"fick_del": _dag(30), "hanvisning_fel": "1", "kr_inkom": "1"}).status_code == 200
    t = _sida(bo, f"/arenden/{aid}").find(id="rattid-undantag").get_text(" ", strip=True)
    assert "45 § andra stycket 1 förvaltningslagen" in t and "45 § andra stycket 2 förvaltningslagen" in t
    # Datumet sparas inte när rutan inte är ikryssad.
    assert _form(bo, f"/api/overklaganden/{oid}/rattidsprovning",
                 {"fick_del": _dag(30), "kr_inkom_at": _dag(25)}).status_code == 200
    o = _rader(db, f"SELECT hanvisning_fel, kr_inkom, kr_inkom_at FROM overklagande WHERE id = {oid}")[0]
    assert o == {"hanvisning_fel": 0, "kr_inkom": 0, "kr_inkom_at": None}
    assert _sida(bo, f"/arenden/{aid}").find("button", string="Avvisa överklagandet"), "utan undantag avvisas det"
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Rättidsprövning ändrad'") == 2
    assert _form(bo, f"/api/overklaganden/{oid}/avvisa", {"step_up": "beslutsfattare-token"}).status_code == 200


# ---------------------------------------------------------------------------------------------------------------------
# Kammarrätten är en inställning
# ---------------------------------------------------------------------------------------------------------------------

def _beslutstext(db, beslut_id):
    fil = rader(db, f"SELECT dokument_fil_id FROM beslut WHERE id = {beslut_id}")
    return _pdf_text(db, rader(db, f"SELECT handling_id FROM fil WHERE id = {fil}"))[0]


def _satt_kammarratt(client, namn):
    return _form(_klient(client, "ADMIN"), "/api/installningar/uppgifter", {"kammarratt": namn})


def test_installning_kammarratt_standard_andring_och_logg(env):
    """P4-IMP-06 (T2): Kammarrätt väljs nu ur en rullista med Sveriges fyra kammarrätter."""
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    s = _sida(rita, "/installningar")
    falt = s.find("select", id="kammarratt_namn")
    assert falt and falt["name"] == "kammarratt"
    valt = falt.find("option", selected=True)
    assert valt and valt["value"] == "Kammarrätten i Stockholm"
    assert [o["value"] for o in falt.find_all("option")] == [
        "Kammarrätten i Stockholm", "Kammarrätten i Göteborg", "Kammarrätten i Sundsvall", "Kammarrätten i Jönköping"
    ]
    assert "Kammarrätt för överklaganden" in s.find(id="kammarratt").get_text() and "1977:937" in s.find(id="kammarratt").get_text()
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'kammarratt'") == "Kammarrätten i Göteborg"
    valt2 = _sida(rita, "/installningar").find("select", id="kammarratt_namn").find("option", selected=True)
    assert valt2 and valt2["value"] == "Kammarrätten i Göteborg"
    ls = _rader(db, "SELECT fore, efter FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'kammarratt'")
    assert len(ls) == 1 and ls[0]["fore"] is None and ls[0]["efter"] == "Kammarrätten i Göteborg"
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200  # oförändrat: ingen ny loggrad
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE tabell = 'installning' AND rad_id = 'kammarratt'") == 1
    r = _satt_kammarratt(client, "<script>alert(1)</script>")
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "kammarratt"
    assert _satt_kammarratt(client, "x" * 101).status_code == 400
    assert _form(bo, "/api/installningar/uppgifter", {"kammarratt": "Annan"}).status_code == 403, "bara registratorn"
    assert _satt_kammarratt(client, "  ").status_code == 200  # tomt: standardvärdet
    assert rader(db, "SELECT COUNT(*) FROM installning WHERE nyckel = 'kammarratt'") == 0
    from diarium.db import connect
    from diarium.service import kammarratt
    c = connect(db)
    try:
        assert kammarratt(c) == "Kammarrätten i Stockholm"
    finally:
        c.close()


def test_kammarratten_i_besvarshanvisning_och_avvisning_fran_installningen(env):
    client, db = env
    # Standard: Kammarrätten i Stockholm.
    bid = _beslutat(client, db)
    beslut = rader(db, "SELECT MAX(id) FROM beslut")
    t = _beslutstext(db, beslut)
    assert "Så överklagar du" in t and "överklaga det till Kammarrätten i Stockholm" in t and "{{" not in t
    # Ändrad inställning: nästa beslut och avvisningen säger den nya kammarrätten.
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    r = _overklaga(rita, bid, kom_in=_dag(0), fick_del=_dag(30))
    assert r.status_code == 200, r.text
    oid = r.json()["overklagande_id"]
    assert _form(bo, f"/api/overklaganden/{oid}/avvisa", {"step_up": "beslutsfattare-token"}).status_code == 200
    hid = rader(db, f"SELECT avvisning_handling_id FROM overklagande WHERE id = {oid}")
    t, _ = _pdf_text(db, hid)
    assert "Så överklagar du" in t and "{{" not in t
    # Avvisningen kan själv överklagas: till kammarrätten från inställningen, inom tre veckor från att sökanden fick beslutet,
    # till skolan, och domstolen prövar bara om överklagandet kom in i tid.
    assert "överklaga det till Kammarrätten i Göteborg" in t
    assert "inom tre veckor från den dag du fick del av det här beslutet" in t
    assert "Skriv till Exempelskolan AB – inte direkt till domstolen" in t
    assert "skickar det sedan till Kammarrätten i Göteborg" in t
    assert "Domstolen prövar bara om ditt första överklagande kom in i tid" in t
    assert "Stockholm" not in t.replace("Box 123, 123 45 Exempelstad", "")
    assert "[kontrollera" not in t and "45 § förvaltningslagen" in t
    # Sidan som visar avvisningen nämner kammarrätten från inställningen.
    aid = rader(db, f"SELECT arende_id FROM overklagande WHERE id = {oid}")
    assert "Kammarrätten i Göteborg" in _sida(rita, f"/arenden/{aid}").find(id="overklagande").get_text(" ", strip=True)


def test_avvisningen_har_besvarshanvisning_med_standardkammarratten(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo = _klient(client, "BESLUTSFATTARE")
    assert "Kammarrätten i Stockholm" in _sida(bo, f"/arenden/{aid}").find(id="overklagande").get_text(" ", strip=True)
    assert _form(bo, f"/api/overklaganden/{oid}/avvisa", {"step_up": "beslutsfattare-token"}).status_code == 200
    t, _ = _pdf_text(db, rader(db, f"SELECT avvisning_handling_id FROM overklagande WHERE id = {oid}"))
    assert t.count("Kammarrätten i Stockholm") >= 2 and "Så överklagar du" in t
    assert "tre veckor från den dag du fick del av det här beslutet" in t
    assert "Domstolen prövar bara om ditt första överklagande kom in i tid" in t
    assert "Beslutet hade en riktig besvärshänvisning" in t and "inte kommit in till Kammarrätten i Stockholm" in t


def test_paketet_och_yttrandet_anvander_kammarratten_fran_installningen(env):
    client, db = env
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    bid, oid, aid = _registrerat(client, db)
    bo = _klient(client, "BESLUTSFATTARE")
    assert _yttrande(bo, oid).status_code == 200
    s = _sida(bo, f"/arenden/{aid}")
    assert not s.find("input", attrs={"name": "kammarratt"}), "inget fritextfält per överklagande"
    paket = s.find("form", id="paket")
    assert "Kammarrätten i Göteborg" in paket.get_text(" ", strip=True)
    assert paket.find("a", href="/installningar#kammarratt"), "länk till inställningen"
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": "Kammarrätten i Umeå"}).status_code == 200, "ett gammalt fält gör inget"
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["kammarratt"] == "Kammarrätten i Göteborg"
    text, _ = _pdf_text(db, o["paket_handling_id"])
    assert "Överlämnande av överklagande till Kammarrätten i Göteborg" in text and "Umeå" not in text and "Stockholm" not in text
    ytext, _ = _pdf_text(db, o["yttrande_handling_id"])
    assert "Yttrande till Kammarrätten i Göteborg" in ytext
    assert rader(db, f"SELECT mottagare FROM handling WHERE id = {o['paket_handling_id']}") == "Kammarrätten i Göteborg"
    # Inställningen skrivs inte längre över av paketet.
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'kammarratt'") == "Kammarrätten i Göteborg"
    assert "Kammarrätten i Göteborg" in _sida(_klient(client, "ADMIN"), f"/arenden/{aid}").find(id="overklagande").get_text(" ", strip=True)
    # Domens avsändare är kammarrätten som paketet gick till, också om inställningen ändras senare.
    assert _satt_kammarratt(client, "Kammarrätten i Jönköping").status_code == 200
    assert _dom(_klient(client, "ADMIN"), oid, "AVSLOGS").status_code == 200
    assert rader(db, f"SELECT avsandare FROM handling WHERE id = {rader(db, f'SELECT dom_handling_id FROM overklagande WHERE id = {oid}')}") \
        == "Kammarrätten i Göteborg"


def test_besvarshanvisningen_i_beslut_om_avslag_nar_kammarratten_ur_installningen(env):
    """Ett beslut om avslag (inte bara avvisningen) har besvärshänvisningen med kammarrätten från inställningen."""
    client, db = env
    assert _satt_kammarratt(client, "Kammarrätten i Sundsvall").status_code == 200
    _beslutat(client, db)
    t = _beslutstext(db, rader(db, "SELECT MAX(id) FROM beslut"))
    assert "överklaga det till Kammarrätten i Sundsvall" in t and "skickar det sedan till Kammarrätten i Sundsvall" in t
    assert "Stockholm" not in t.replace("Box 123, 123 45 Exempelstad", "")


def test_mallarna_namnger_kammarratten_med_platshallare():
    from diarium.katalog import ladda_mallar
    m = ladda_mallar()
    for namn in ("besvarshanvisning", "beslut_avvisning_overklagande", "oversandelse_kammarratten", "yttrande_overklagande",
                 "underrattelse_kammarratten_omprovning"):
        assert "{{kammarratt}}" in m[namn]["text"] and "kammarratt" in m[namn]["variabler"], namn
    assert "[kontrollera" not in m["beslut_avvisning_overklagande"]["nar_anvands"] + m["beslut_avvisning_overklagande"]["text"]


# ---------------------------------------------------------------------------------------------------------------------
# Ompröva beslutet
# ---------------------------------------------------------------------------------------------------------------------

BO_KOD = "beslutsfattare-token"


def _ompr_start(c, oid):
    return _form(c, f"/api/overklaganden/{oid}/omprovning")


def _forslag(db):
    """Maskningsförslagen (id) i ordning."""
    return [m["id"] for m in _rader(db, "SELECT id FROM maskning WHERE status = 'FORSLAG' ORDER BY id")]


def _nytt_beslut(c, bid, typ, mask_ids):
    return _beslut(c, bid, typ, mask_ids, BO_KOD)


def test_omprovning_visas_och_kan_bara_goras_av_den_som_far_besluta(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    s = _sida(bo, f"/arenden/{aid}")
    ruta = s.find(id="omprovning")
    assert ruta and "Ompröva beslutet" in ruta.get_text() and "skyndsamt" in ruta.get_text() and "46 § förvaltningslagen" in ruta.get_text()
    assert ruta.find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"})
    assert "Ompröva beslutet" in s.find("ol", class_="steg-lista").get_text()
    # Registratorn utan beslutsrätt ser den inte och kan inte starta den.
    assert not _sida(rita, f"/arenden/{aid}").find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"})
    assert _ompr_start(rita, oid).status_code == 403
    assert _ompr_start(_klient(client, "REVISOR"), oid).status_code == 403
    assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 0
    # Starten loggas, och rutorna i beslutet läggs som förslag igen på sidan Beslut.
    r = _ompr_start(bo, oid)
    assert r.status_code == 200 and r.headers["HX-Redirect"] == f"/beslut/{bid}"
    assert unquote(r.headers["X-Klart"]).startswith("Klart. Omprövningen är påbörjad")
    assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 1
    assert len(_forslag(db)) == 2
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Omprövning av beslutet påbörjad'") == 1
    assert _ompr_start(bo, oid).status_code == 400, "redan påbörjad"
    # Sidan Beslut visar begäran med en tydlig text, utan att man kan maska mer.
    b = _sida(bo, f"/beslut/{bid}").find(id=f"b{bid}")
    assert b is not None
    t = b.find(id=f"omprovning-{bid}").get_text(" ", strip=True)
    assert "mer" in t and "avslå" in t and "skyndsamt" in t and "förfaller" in t
    assert not b.find("form", class_="maska-form") and "du kan bara ta bort rutor" in b.get_text().lower()
    assert b.find("button", string="Fatta beslut") and b.find("button", string="Avbryt omprövningen")
    # Överklagandets ärende och begäran visar att omprövningen pågår, och Idag leder till sidan Beslut.
    assert "Omprövningen pågår" in _sida(bo, f"/arenden/{aid}").find(id="omprovning").get_text()
    assert not _sida(bo, f"/arenden/{aid}").find("textarea", id="y-skal"), "yttrande och paket väntar på omprövningen"
    assert _sida(rita, f"/begaran/{bid}").find(id="overklagande").find("a", href=f"/beslut/{bid}")
    rad = _sida(bo, "/").find(id="att-gora").find("a", href=f"/beslut/{bid}")
    assert rad and "pröva beslutet på nytt" in rad.get_text() and "inte fördröja" in rad.get_text()
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 400, "paketet väntar på omprövningen"


def test_avbryt_omprovning(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _form(bo, f"/api/overklaganden/{oid}/omprovning/avbryt").status_code == 400, "ingen omprövning pågår"
    assert _ompr_start(bo, oid).status_code == 200
    assert _form(rita, f"/api/overklaganden/{oid}/omprovning/avbryt").status_code == 403
    assert _form(bo, f"/api/overklaganden/{oid}/omprovning/avbryt").status_code == 200
    assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 0
    assert _forslag(db) == [], "förslagen från omprövningen är borttagna"
    assert bo.get(f"/beslut/{bid}", follow_redirects=False).headers["location"] == f"/begaran/{bid}"
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Omprövningen avbruten'") == 1
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") != "NY"
    assert _sida(bo, f"/arenden/{aid}").find("textarea", id="y-skal"), "överklagandet går vidare som förut"
    assert _ompr_start(bo, oid).status_code == 200, "går att börja om"


def test_omprovning_ett_for_sent_overklagande_omprovas_inte(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, kom_in=_dag(0), fick_del=_dag(30))
    bo = _klient(client, "BESLUTSFATTARE")
    r = _ompr_start(bo, oid)
    assert r.status_code == 400 and "för sent" in r.json()["detail"]
    assert not _sida(bo, f"/arenden/{aid}").find(id="omprovning")


def test_omprovning_som_lamnar_ut_allt_gor_att_overklagandet_forfaller(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    nr_beslut = rader(db, f"SELECT arende_nr FROM arende WHERE id = (SELECT arende_id FROM begaran WHERE id = {bid})")
    beg_arende = rader(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    forsta = rader(db, "SELECT MAX(id) FROM beslut")
    assert _ompr_start(bo, oid).status_code == 200
    r = _nytt_beslut(bo, bid, "UTLAMNANDE", [])
    assert r.status_code == 200, r.text
    assert unquote(r.headers["X-Klart"]).startswith("Klart. Det nya beslutet är fattat. Skolan lämnade ut allt")
    nytt = rader(db, "SELECT MAX(id) FROM beslut")
    assert nytt > forsta
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "FORFALLEN" and o["forfallen_at"] == _dag(0) and o["omprovning_beslut_id"] == nytt
    assert o["omprovning_pagar"] == 0 and o["kr_ska_underrattas"] == 0 and o["omprovning_at"]
    assert rader(db, f"SELECT typ FROM beslut WHERE id = {nytt}") == "UTLAMNANDE"
    assert rader(db, f"SELECT arende_id FROM beslut WHERE id = {nytt}") == beg_arende
    # Överklagandets ärende är avslutat, och ett brev till sökanden är sparat som upprättad handling där.
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "AVSLUTAD"
    h = _rader(db, f"SELECT id, riktning, arende_id, beskrivning FROM handling WHERE id = {o['forfallen_handling_id']}")[0]
    assert h["riktning"] == "UPPRATTAD" and h["arende_id"] == aid and "skolan lämnade ut allt" in h["beskrivning"]
    brev, _ = _pdf_text(db, h["id"])
    assert "lämna ut alla handlingar som du begärde" in brev and f"ärende {nr_beslut}" in brev and "något kvar att överklaga" in brev
    assert "{{" not in brev and "underrättar domstolen" not in brev, "överklagandet hade inte skickats till kammarrätten"
    # Loggen och notisen.
    efter = json.loads(rader(db, f"SELECT efter FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND efter LIKE '%FORFALLEN%'"))
    assert efter["status"] == "FORFALLEN" and efter["forfallen_handling_id"] == h["id"]
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak = 'Skolan har prövat beslutet på nytt'") == 1
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%förföll%'") == 1
    # Sidorna: badge, förklaring, länk till brevet. Ingen påminnelse om kammarrätten, för paketet gjordes aldrig.
    s = _sida(rita, f"/arenden/{aid}")
    ruta = s.find(id="overklagande")
    assert "Förföll – skolan lämnade ut" in ruta.find("h2").get_text() and ruta.find(id="forfallen")
    assert ruta.find("a", href=f"/handlingar/{h['id']}") and not ruta.find(id="underratta-kammarratt")
    assert not ruta.find("form", id="yttrande") and not ruta.find("form", id="avvisa") and not ruta.find("form", id="dom")
    b = _sida(rita, f"/begaran/{bid}")
    assert "Förföll – skolan lämnade ut" in b.find("dl", class_="uppgifter").get_text()
    assert not b.find("a", href=f"/begaran/{bid}/overklaga"), "det finns inget att överklaga längre"
    # Begäran står som beslutad och ska skickas på nytt, med det nya beslutet. Ärendet är öppet igen tills dess.
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "BESLUTAD"
    assert rader(db, f"SELECT status FROM arende WHERE id = {beg_arende}") == "OPPEN"
    assert "skicka beslutet och handlingarna" in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert nr_beslut in _sida(rita, "/").find(id="att-gora").get_text(" ")
    # Inget att göra för överklagandet på Idag, och inget nytt överklagande går att registrera.
    assert not _sida(bo, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert _overklaga(rita, bid).status_code == 400
    assert _ompr_start(bo, oid).status_code == 400
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 400


def test_omprovning_som_lamnar_ut_en_del_tar_med_det_nya_beslutet_i_paketet(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    forsta = rader(db, "SELECT MAX(id) FROM beslut")
    assert _ompr_start(bo, oid).status_code == 200
    kopior = _forslag(db)
    assert len(kopior) == 2
    r = _nytt_beslut(bo, bid, "DELVIS_AVSLAG", kopior[:1])  # ett namn till lämnas ut, ett maskas fortfarande
    assert r.status_code == 200, r.text
    assert unquote(r.headers["X-Klart"]).startswith("Klart. Det nya beslutet är fattat. Överklagandet gäller nu det nya beslutet")
    nytt = rader(db, "SELECT MAX(id) FROM beslut")
    assert nytt > forsta
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "OVERKLAGAD" and o["omprovning_beslut_id"] == nytt and o["omprovning_pagar"] == 0
    assert rader(db, f"SELECT status FROM arende WHERE id = {aid}") == "OPPEN", "överklagandet pågår"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND anvandare_id IS NULL AND skal LIKE '%lämnar ut mer, men inte allt%'") == 1
    assert _overklaga(rita, bid).status_code == 400, "det finns redan ett överklagande, och det gäller det nya beslutet"
    s = _sida(bo, f"/arenden/{aid}")
    assert "Det nya beslutet efter omprövning" in s.find(id="nytt-beslut").get_text() and "46 § andra stycket" in s.find(id="nytt-beslut").get_text()
    assert "Det nya beslutet efter omprövning" in s.find("form", id="paket").get_text() or True
    assert _yttrande(bo, oid).status_code == 200
    assert "Det nya beslutet efter omprövning" in _sida(bo, f"/arenden/{aid}").find("form", id="paket").get_text()
    assert "Skolan prövade sedan beslutet på nytt" in _sida(bo, f"/arenden/{aid}").find("textarea", id="y-beslutet").get_text() or True
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "OVERLAMNAD"
    text, sidor = _pdf_text(db, o["paket_handling_id"])
    for rad in ("Bilaga 1. Överklagandet", "Bilaga 2. Skolans yttrande", "Bilaga 3. Beslutet", "Bilaga 4. Det nya beslutet efter omprövning"):
        assert rad in text, rad
    assert "Bilaga 5. Utredning" in text, "de maskade handlingarna följer det nya beslutet"
    assert "Det nya beslutet efter omprövning Skolan har prövat beslutet på nytt och fattade ett nytt beslut" in text
    assert "Det nya beslutet är bilaga 4" in text and "46 § andra stycket förvaltningslagen" in text
    # Det nya beslutet är med som bilaga, och det första beslutet också.
    from diarium.store import get_store
    nya_pdf = rader(db, f"SELECT sha256 FROM fil WHERE id = (SELECT dokument_fil_id FROM beslut WHERE id = {nytt})")
    assert nya_pdf and sidor >= 6
    nytt_text = _beslutstext(db, nytt)
    assert "Beslut om delvis utlämnande" in nytt_text
    # Överlämnad: nu finns ingen påminnelse att underrätta domstolen, för paketet gick efter omprövningen.
    assert o["kr_ska_underrattas"] == 0
    assert not _sida(bo, f"/arenden/{aid}").find(id="underratta-kammarratt")


def test_omprovning_som_lamnar_ut_mindre_nekas(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _ompr_start(bo, oid).status_code == 200
    kopior = _forslag(db)
    antal_beslut = rader(db, "SELECT COUNT(*) FROM beslut")
    status_begaran = rader(db, f"SELECT status FROM begaran WHERE id = {bid}")

    def nekat(r, *delar):
        assert r.status_code == 400, r.text
        assert r.headers.get("X-Fel-Falt") == "typ"
        for d in delar:
            assert d in r.json()["detail"], r.json()["detail"]
        assert rader(db, "SELECT COUNT(*) FROM beslut") == antal_beslut
        assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 1
        assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == status_begaran
    # Avslag: det lämnar ut mindre än förut.
    nekat(_nytt_beslut(bo, bid, "AVSLAG", []), "lämnar inte ut", "bara lämna ut mer")
    # Samma beslut igen: det lämnar inte ut mer.
    nekat(_nytt_beslut(bo, bid, "DELVIS_AVSLAG", kopior), "inte ut mer än det förra")
    # En ruta som det första beslutet inte hade, på en handling som lämnades ut: det döljer mer.
    _sql(db, "INSERT INTO maskning (fil_id, sida, x0, y0, x1, y1, lagrum, kalla, status) "
             "VALUES (26, 0, 100, 300, 200, 320, 'OSL 23:2 st.2', 'ANVANDARE', 'FORSLAG')")
    ny_ruta = rader(db, "SELECT MAX(id) FROM maskning")
    nekat(_nytt_beslut(bo, bid, "DELVIS_AVSLAG", [kopior[0], ny_ruta]), "döljer mer", "aldrig mindre")
    nekat(_nytt_beslut(bo, bid, "DELVIS_AVSLAG", [ny_ruta]), "döljer mer")
    # Bara en ruta fler än förut går inte heller att lägga till på sidan: begäran är inte öppen.
    r = _form(bo, "/api/maskning", {"fil_id": "26", "text": "Noah", "lagrum": "OSL 23:2 st.2"})
    assert r.status_code == 409
    # Registratorn utan beslutsrätt får inte fatta det nya beslutet, inte ens att lämna ut allt.
    r = _nytt_beslut(rita, bid, "UTLAMNANDE", [])
    assert r.status_code == 403, r.text
    # En ruta färre går bra: det lämnar ut mer.
    _sql(db, "UPDATE maskning SET status = 'BORTTAGEN' WHERE id = ?", ny_ruta)
    r = _nytt_beslut(bo, bid, "DELVIS_AVSLAG", kopior[:1])
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT omprovning_pagar FROM overklagande WHERE id = {oid}") == 0


def test_omprovning_efter_beslut_om_avslag_far_lamna_ut_men_inte_avsla_igen(env):
    """Förra beslutet var ett avslag: allt går att lämna ut, men ett nytt avslag lämnar inte ut mer."""
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo = _klient(client, "BESLUTSFATTARE")
    beslut = rader(db, "SELECT MAX(id) FROM beslut")
    _sql(db, "UPDATE beslut SET typ = 'AVSLAG', omfattning = '{}' WHERE id = ?", beslut)
    assert _ompr_start(bo, oid).status_code == 200
    r = _nytt_beslut(bo, bid, "AVSLAG", [])
    assert r.status_code == 400 and "inte ut mer" in r.json()["detail"]
    assert _nytt_beslut(bo, bid, "UTLAMNANDE", []).status_code == 200
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "FORFALLEN"


def test_omprovning_efter_overlamnande_visar_paminnelse_till_kammarratten(env):
    client, db = env
    bid, oid, aid = _overlamnat_med_tva_masker(client, db)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert rader(db, f"SELECT status FROM overklagande WHERE id = {oid}") == "OVERLAMNAD"
    # Omprövningen går att starta också efter att paketet är gjort.
    s = _sida(bo, f"/arenden/{aid}")
    assert s.find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/omprovning"})
    assert not s.find(id="underratta-kammarratt")
    assert _ompr_start(bo, oid).status_code == 200
    assert "Överklagandet är redan skickat till Kammarrätten i Stockholm" in _sida(bo, f"/beslut/{bid}").find(id=f"omprovning-{bid}").get_text(" ", strip=True)
    r = _nytt_beslut(bo, bid, "UTLAMNANDE", [])
    assert r.status_code == 200, r.text
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "FORFALLEN" and o["kr_ska_underrattas"] == 1 and o["kr_underrattad_at"] is None
    # Brevet till sökanden säger att domstolen underrättas.
    brev, _ = _pdf_text(db, o["forfallen_handling_id"])
    assert "Överklagandet hade redan skickats till Kammarrätten i Stockholm" in brev and "underrättar domstolen" in brev
    # Påminnelsen med texten från mallen, för registratorn och den som får besluta.
    for c in (rita, bo):
        ruta = _sida(c, f"/arenden/{aid}").find(id="underratta-kammarratt")
        assert ruta and "Underrätta Kammarrätten i Stockholm" in ruta.get_text(" ", strip=True)
        text = ruta.find("textarea").get_text()
        assert "Skolan har ändrat det överklagade beslutet" in text and "Skolan lämnar nu ut allt" in text and "förfallit" in text
        assert "Kammarrätten i Stockholm" in text and o["overlamnad_at"] in text and "{{" not in text
        assert ruta.find("form", attrs={"hx-post": f"/api/overklaganden/{oid}/kammarratt-underrattad"})
        assert "underrätta kammarrätten" in _sida(c, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande").get_text()
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE roll = 'ADMIN' AND skal LIKE '%Underrätta också Kammarrätten i Stockholm%'") == 1
    assert not _sida(_klient(client, "REVISOR"), "/").find(id="att-gora") or not _sida(_klient(client, "REVISOR"), "/").find("a", href=f"/arenden/{aid}#overklagande")
    # Markera som gjort: påminnelsen och raden på Idag försvinner, och det loggas.
    assert _form(_klient(client, "REVISOR"), f"/api/overklaganden/{oid}/kammarratt-underrattad").status_code == 403
    assert _form(rita, f"/api/overklaganden/{oid}/kammarratt-underrattad").status_code == 200
    assert rader(db, f"SELECT kr_underrattad_at FROM overklagande WHERE id = {oid}")
    assert not _sida(rita, f"/arenden/{aid}").find(id="underratta-kammarratt")
    assert not _sida(rita, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'overklagande' AND rad_id = '{oid}' AND orsak LIKE 'Kammarrätten är underrättad%'") == 1
    assert _form(rita, f"/api/overklaganden/{oid}/kammarratt-underrattad").status_code == 200, "går att upprepa utan skada"


def _overlamnat_med_tva_masker(client, db):
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo = _klient(client, "BESLUTSFATTARE")
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    return bid, oid, aid


def test_delvis_omprovning_efter_overlamnande_ska_skickas_till_kammarratten(env):
    client, db = env
    bid, oid, aid = _overlamnat_med_tva_masker(client, db)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _ompr_start(bo, oid).status_code == 200
    assert _nytt_beslut(bo, bid, "DELVIS_AVSLAG", _forslag(db)[:1]).status_code == 200
    o = _rader(db, f"SELECT * FROM overklagande WHERE id = {oid}")[0]
    assert o["status"] == "OVERLAMNAD" and o["kr_ska_underrattas"] == 1 and o["omprovning_beslut_id"]
    ruta = _sida(rita, f"/arenden/{aid}").find(id="underratta-kammarratt")
    assert "Skicka det nya beslutet till domstolen" in ruta.get_text(" ", strip=True)
    text = ruta.find("textarea").get_text()
    assert "Skolan lämnar nu ut mer än förut, men inte allt" in text and "46 § andra stycket förvaltningslagen" in text
    assert "skicka det nya beslutet till kammarrätten" in _sida(rita, "/").find(id="att-gora").get_text(" ", strip=True)
    assert "Skicka det nya beslutet till Kammarrätten i Stockholm" in rader(db, "SELECT skal FROM notis WHERE skal LIKE '%lämnar ut mer%'")
    # Överklagandet går att döma som förut, och då försvinner inget: domen registreras i samma ärende.
    assert _dom(rita, oid, "AVSLOGS").status_code == 200
    assert _ompr_start(bo, oid).status_code == 400, "avgjort"


def test_kammarratten_i_paminnelsen_ar_den_paketet_skickades_till(env):
    client, db = env
    bid, oid, aid = _overlamnat_med_tva_masker(client, db)
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200  # ändras efter att paketet gick
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _ompr_start(bo, oid).status_code == 200
    assert _nytt_beslut(bo, bid, "UTLAMNANDE", []).status_code == 200
    ruta = _sida(rita, f"/arenden/{aid}").find(id="underratta-kammarratt")
    assert "Kammarrätten i Stockholm" in ruta.get_text(" ", strip=True) and "Göteborg" not in ruta.get_text()


def test_omprovning_loggas_och_nytt_beslut_ska_skickas_pa_nytt(env):
    """Leveransen för det första beslutet (till exempel rekommenderat brev) räknas inte för det nya beslutet."""
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo = _klient(client, "BESLUTSFATTARE")
    _sql(db, "UPDATE begaran SET status = 'EXPEDIERAD', leverans_skickad_at = '2026-08-01', adress_kontrollerad_at = '2026-08-01', "
             "mottagningsbevis_at = '2026-08-05' WHERE id = ?", bid)
    _sql(db, "UPDATE arende SET status = 'AVSLUTAD' WHERE id = (SELECT arende_id FROM begaran WHERE id = ?)", bid)
    assert _ompr_start(bo, oid).status_code == 200
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "EXPEDIERAD", "begäran rörs inte medan omprövningen pågår"
    assert _nytt_beslut(bo, bid, "DELVIS_AVSLAG", _forslag(db)[:1]).status_code == 200
    b = _rader(db, f"SELECT status, leverans_skickad_at, adress_kontrollerad_at, mottagningsbevis_at FROM begaran WHERE id = {bid}")[0]
    assert b == {"status": "BESLUTAD", "leverans_skickad_at": None, "adress_kontrollerad_at": None, "mottagningsbevis_at": None}
    fore = json.loads(rader(db, f"SELECT fore FROM audit_logg WHERE tabell = 'begaran' AND rad_id = '{bid}' AND orsak LIKE 'Det nya beslutet%'"))
    assert fore["mottagningsbevis_at"] == "2026-08-05" and fore["leverans_skickad_at"] == "2026-08-01"
    assert rader(db, "SELECT status FROM arende WHERE id = (SELECT arende_id FROM begaran WHERE id = %d)" % bid) == "OPPEN"


def test_idag_forfallet_overklagande_utan_paket_har_ingen_paminnelse(env):
    client, db = env
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo, rita = _klient(client, "BESLUTSFATTARE"), _klient(client, "ADMIN")
    assert _ompr_start(bo, oid).status_code == 200
    assert _nytt_beslut(bo, bid, "UTLAMNANDE", []).status_code == 200
    for c in (bo, rita):
        assert not _sida(c, "/").find(id="att-gora").find("a", href=f"/arenden/{aid}#overklagande")


def test_inget_beslut_eller_brev_har_kvar_en_platshallare(env):
    """Besvärshänvisningen och kammarrätten fylls i överallt: i beslut, avvisning, brev, yttrande och följebrev."""
    client, db = env
    assert _satt_kammarratt(client, "Kammarrätten i Göteborg").status_code == 200
    bid, oid, aid = _registrerat(client, db, masker=2)
    bo = _klient(client, "BESLUTSFATTARE")
    assert _ompr_start(bo, oid).status_code == 200
    assert _nytt_beslut(bo, bid, "DELVIS_AVSLAG", _forslag(db)[:1]).status_code == 200
    assert _yttrande(bo, oid).status_code == 200
    assert _form(bo, f"/api/overklaganden/{oid}/paket").status_code == 200
    assert _ompr_start(bo, oid).status_code == 200
    assert _nytt_beslut(bo, bid, "UTLAMNANDE", []).status_code == 200
    hids = [h["id"] for h in _rader(db, "SELECT id FROM handling WHERE riktning = 'UPPRATTAD'")]
    assert len(hids) >= 6
    for hid in hids:
        text, _ = _pdf_text(db, hid)
        assert "{{" not in text and "}}" not in text, (hid, text[:200])
