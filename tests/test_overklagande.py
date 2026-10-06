"""Överklagande av ett beslut: registrera, rättidsprövning, yttrande, paket till kammarrätten, avvisning, dom,
korshänvisningar mellan ärenden och raden på Idag."""
import json
import sqlite3
from datetime import date, timedelta
from urllib.parse import urlencode

import pymupdf as fitz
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


def _beslutat(client, db):
    """Bo beslutar delvis avslag (Noah Bergs namn maskas) i Karins begäran. Beslutet flyttas 60 dagar bakåt, så att
    tiden för att överklaga kan räknas från olika dagar. Returnerar begäranss id."""
    bid = _karins_begaran(db)
    bo = _klient(client, "BESLUTSFATTARE")
    ai = rader(db, "SELECT MIN(id) FROM maskning WHERE kalla = 'AI' AND status = 'FORSLAG'")
    r = _beslut(bo, bid, "DELVIS_AVSLAG", [ai], "beslutsfattare-token")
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


def _registrerat(client, db, kom_in=None, fick_del=None):
    """Beslut + registrerat överklagande. Returnerar (begäran, överklagande, ärende)."""
    bid = _beslutat(client, db)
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
    assert _form(bo, f"/api/overklaganden/{oid}/paket", {"kammarratt": " "}).status_code == 400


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
    assert _form(bo, url, {"step_up": "fel"}).status_code == 403
    assert _form(bo, url).status_code == 403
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
    # På sidan Beslut, i listan Senaste beslut.
    rad = _sida(rita, "/beslut").find("tr", attrs={"data-beslut": str(rader(db, "SELECT MAX(id) FROM beslut"))})
    assert rad.find("a", href=knapp, string="Registrera överklagande")
    assert not _sida(bo, "/beslut").find("a", href=knapp)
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
    for roll, status in (("ADMIN", 200), ("BESLUTSFATTARE", 200), ("REVISOR", 403)):
        c = _klient(client, roll)
        assert c.get(f"/arenden/{aid}").status_code == status, roll
    assert _klient(client, "ADMIN").get(f"/begaran/{bid}/overklaga").status_code == 200
    assert _klient(client, "ADMIN").get("/begaran/99999/overklaga").status_code == 404
