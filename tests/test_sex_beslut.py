"""Sex beslut från UX-svepet (docs/plan/2026-11-13_sex_beslut.md): S1–S6."""
import sqlite3
from datetime import date, timedelta

import fitz
import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _cid(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def test_s1_rektorn_skriver_planen_och_sparr_mot_andra_dokument_och_roller(env):
    """S1: rektorn får bara skriva/registrera plan_krankande; andra dokument och andra roller får 403."""
    client, db = env
    # 1. Negativa kontroller först (före registrering av planen).
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/installningar/styrdokument/beslut_gallring").status_code == 403
    assert client.get("/installningar/styrdokument").status_code == 403
    assert client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."}, headers=_h(client)).status_code == 403
    logga_in(client, "ADMIN")
    sid_rutin = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."}, headers=_h(client)).json()["id"]
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/api/styrdokument/{sid_rutin}/pdf").status_code == 403
    assert client.post(f"/api/styrdokument/{sid_rutin}/ta-bort", headers=_h(client)).status_code == 403
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.get("/installningar/styrdokument/plan_krankande", follow_redirects=False).status_code == 403, roll
        assert client.post("/api/styrdokument/plan_krankande/utkast", data={"text": "# P\n\nx"}, headers=_h(client)).status_code == 403, roll
        assert not BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser").find("a", href="/installningar/styrdokument/plan_krankande")

    # 2. Rektorn skriver, tar ut PDF och registrerar underskriven plan -> punkten på Idag försvinner, inga namn i loggen.
    logga_in(client, "BESLUTSFATTARE")
    punkt = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora").find("a", href="/installningar/styrdokument/plan_krankande")
    assert punkt and "plan mot kränkande behandling" in punkt.get_text(" ").lower()
    s_pl = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert "Fråga rektorn" not in s_pl.get_text() and s_pl.find("a", href="/installningar/styrdokument/plan_krankande")
    s_ed = BeautifulSoup(client.get("/installningar/styrdokument/plan_krankande").text, "html.parser")
    assert s_ed.select_one("#sd-text") and s_ed.find("a", href="/plan-mot-krankande-behandling")
    sid = client.post("/api/styrdokument/plan_krankande/utkast",
                      data={"text": "# Plan mot kränkande behandling\n\nVi förebygger kränkningar med rastvakter och samtal i klasserna."},
                      headers=_h(client)).json()["id"]
    assert BeautifulSoup(client.get("/installningar/styrdokument/plan_krankande").text, "html.parser").select_one(f"#underskrift a[href='/api/styrdokument/{sid}/pdf']")
    assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 200
    assert client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("plan.jpg", b"\xff\xd8plan", "image/jpeg")},
                       data={"bekraftar": "1"}, headers=_cid(client)).status_code == 200
    assert "rastvakter" in BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser").find(id="plan").get_text()
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert not ag or not ag.find("a", href="/installningar/styrdokument/plan_krankande")
    assert "Bo" not in (rader(db, "SELECT group_concat(COALESCE(orsak, ''), ' ') FROM audit_logg WHERE tabell = 'styrdokument'") or "")


def test_s2_s4_s5c_s5d_diarieutdrag_forklaring_handbocker_och_sammansatt_sok(env):
    """S2 (GDPR i diarieutdrag), S4 (403-förklaring), S5c (egna handböcker) och S5d (sök i sammansatta ord)."""
    from diarium.service import diarieutdrag_bygg
    client, db = env

    # S4 + S5c: EHT & HUVUDMAN får förklaring på andras sidor och egna handböcker med fungerande länkar.
    for roll, start, text, namn, rubrik, annan in (
        ("EHT", "/eht", "Elevhälsoteamet arbetar i Elevärenden", "eht", "Handbok för elevhälsan", "huvudman"),
        ("HUVUDMAN", "/huvudman", "Huvudmannen arbetar på sin egen sida", "huvudman", "Handbok för huvudman", "eht"),
    ):
        logga_in(client, roll)
        r0 = client.get("/", follow_redirects=False)
        assert r0.status_code == 303 and r0.headers["location"] == start
        for vag in ("/sok", "/installningar", "/kalendarium"):
            r4 = client.get(vag, follow_redirects=False, headers={"accept": "text/html"})
            assert r4.status_code == 403 and text in BeautifulSoup(r4.text, "html.parser").get_text(" ", strip=True) and BeautifulSoup(r4.text, "html.parser").find("a", href="/")
        assert client.get("/api/sok?q=x").status_code in (403, 404)
        assert BeautifulSoup(client.get(start).text, "html.parser").select_one('nav a[href="/hjalp"]')
        rh = client.get("/hjalp", follow_redirects=False)
        assert rh.status_code == 303 and rh.headers["location"] == f"/hjalp/handbok/{namn}"
        sh = BeautifulSoup(client.get(f"/hjalp/handbok/{namn}").text, "html.parser")
        assert rubrik in sh.get_text(" ") and sh.select_one("a.tillbaka-lank")["href"] == start
        for a in sh.select("main a[href^='/']"):
            href = a["href"].split("#")[0]
            if href and not href.startswith(("/hjalp", "/static")):
                assert client.get(href, follow_redirects=False).status_code in (200, 303), (roll, href)
        for vag in (f"/hjalp/handbok/{annan}", "/hjalp/handbok/admin"):
            assert client.get(vag, follow_redirects=False).status_code == 403

    # S2 + S5c (ADMIN): registratorn ser /sok, båda handböckerna, och diarieutdraget maskar GDPR-sökande.
    logga_in(client, "ADMIN")
    assert client.get("/sok").status_code == 200
    sh_a = BeautifulSoup(client.get("/hjalp").text, "html.parser")
    assert sh_a.select_one('a[href="/hjalp/handbok/eht"]') and sh_a.select_one('a[href="/hjalp/handbok/huvudman"]')
    r_csv = client.get("/diarieutdrag.csv")
    assert r_csv.status_code == 200 and "Anders Berg" not in r_csv.text and "anders.berg" not in r_csv.text
    rader_ = [x.split(";") for x in r_csv.text.lstrip("\ufeff").splitlines()]
    gdpr = [x for x in rader_ if "registerutdrag enligt GDPR" in x[-1]]
    assert gdpr and all(x[4] == "[sekretess]" and x[5] == "[sekretess]" for x in gdpr)
    assert any(x[4] not in ("", "[sekretess]") for x in rader_[1:] if "GDPR" not in x[-1])
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    utdrag_txt, _ = diarieutdrag_bygg(c)
    c.close()
    assert "Anders Berg" not in utdrag_txt and "[sekretess]" in utdrag_txt and "Anders Berg" in client.get("/sok.csv").text

    # S5d: sök i sammansatta ord.
    def _pdf_handling(text_, beskr):
        d = fitz.open()
        d.new_page().insert_text((72, 72), text_)
        hid = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD"},
                          files=[("filer", ("p.pdf", d.tobytes(), "application/pdf"))], headers=_cid(client), follow_redirects=False).json()["nya"][0]
        assert client.post(f"/api/handlingar/{hid}?godkann=1", data={
            "beskrivning": beskr, "riktning": "UPPRATTAD", "allman_status": "ALLMAN", "process_kod": "9.9",
            "kanal": "EGEN", "datum": "2026-09-01T10:00"}, headers=_cid(client), follow_redirects=False).status_code in (200, 303)
        return hid

    def _traffar(q):
        s = BeautifulSoup(client.get("/sok", params={"q": q}).text, "html.parser")
        return {int(a["href"].rsplit("/", 1)[1]) for a in s.select('main a[href^="/handlingar/"]') if a["href"].rsplit("/", 1)[1].isdigit()}

    a = _pdf_handling("Kvartalets styrelseprotokoll fran mars.", "Handling A om kvartalet")
    b = _pdf_handling("Mote i styrelsen. Protokoll fort av sekreteraren.", "Handling B om mötet")
    c_h = _pdf_handling("Styrelsen har ett nytt kontor.", "Handling C")
    for q in ("protokoll", "styrelseprotokoll"):
        t = _traffar(q)
        assert a in t and b in t and c_h not in t, (q, t)
    assert c_h not in _traffar("tor")


@pytest.mark.usefixtures("klagomal_ai")
def test_s3_klagomalet_gar_i_steg_och_avslutas_forst_nar_det_ar_besvarat(env):
    from test_klagomal import _klagomal
    client, _ = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    steg = lambda s, **d: client.post(f"/api/klagomal/{aid}/steg", data={"steg": s, **d}, headers=_cid(client))  # noqa: E731
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert [b.get_text(strip=True) for b in s.select(".klagomal-knappar button") if "sekundar" not in (b.get("class") or [])] == ["Klaganden har fått kvittot"]
    beslut = s.select_one("#klagomal-beslut-steg")
    assert beslut and beslut.name == "details" and not beslut.has_attr("open") and "Efter steg 7" in beslut.get_text(" ")
    assert not s.select_one("#avsluta").select("button") and "när styrelsen har beslutat" in s.select_one("#avsluta").get_text(" ")
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client)).status_code == 409

    assert client.post(f"/api/klagomal/{aid}/fraga", data={"text": "Vilken undervisningstid gäller?"}, headers=_cid(client)).status_code == 200
    assert steg("begar_yttrande", yttrande_senast="2027-12-01").status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s2 = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    kort = s2.select("#klagomal > details, #klagomal > section")
    assert kort and kort[0].get("id") == "klagomal-fragor" and kort[0].has_attr("open") and "Yttrandet är klart" in kort[0].get_text(" ")
    assert [l.get_text(strip=True) for l in kort[0].select("label")] == ["Ditt svar", "Ditt yttrande"]
    assert "Styrelsen har ställt frågorna till dig" in kort[0].get_text(" ") and "rektorn svarar" not in kort[0].get_text(" ")
    assert "Rektorn har lämnat yttrandet" not in s2.select_one("#klagomal").get_text(" ")
    lista = s2.select_one("ol.klagomal-steg").get_text(" ", strip=True)
    assert "Ditt yttrande till styrelsen du" in lista and "Rektors yttrande" not in lista
    assert steg("yttrande", yttrande_text="Undervisningstiden följer timplanen.").status_code == 200
    logga_in(client, "ADMIN")
    assert steg("underlag").status_code == 200
    assert BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#klagomal-beslut-steg").has_attr("open")
    assert steg("beslut", beslut_typ="INGA_BRISTER", beslutsform="SAMMANTRADE").status_code == 200
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client)).status_code == 409
    assert steg("aterkoppling").status_code == 200
    s3 = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert not s3.select("#avsluta button") and s3.select_one('#avsluta a[href="#klagomal-avsluta"]') and s3.select_one("#klagomal-avsluta button")
    assert client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client)).status_code == 200


def test_s5a_s5b_s5e_skicka_nytt_losenord_och_systemadmin_idag(env, monkeypatch):
    """S5a (Skicka har ett verb), S5b (nytt lösenord på Mitt konto) och S5e (systemadminens Idag + systemet i ordning)."""
    from diarium import guide, konto
    from test_utlamning import _beslutad, _post, _satt
    client, db = env

    # S5a: steget Skicka.
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'Lisa Holm <lisa@example.se>' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    form = nu.find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"})
    assert [b.get_text(strip=True) for b in form.select("button[type=submit]")] == ["Spara och avsluta"]
    assert "Markera som skickad" in nu.get_text() and "expedier" not in nu.get_text().lower()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": form.find("textarea", attrs={"name": "text"}).get_text()}).status_code == 200
    main_txt = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").find("main").get_text(" ", strip=True)
    assert "Begäran är klar. Svaret sparades" in main_txt and "Diariet har inte skickat det." in main_txt
    assert "Svaret skickades" not in main_txt and "expedier" not in main_txt.lower()

    # S5b: nytt lösenord på Mitt konto.
    logga_in(client, "BESLUTSFATTARE")
    c = sqlite3.connect(db)
    uid = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()[0]
    c.execute("UPDATE anvandare SET losen_hash = ?, epost_verifierad_at = '2026-11-01T08:00:00', aktiverad_at = '2026-11-01T08:00:00' WHERE id = ?",
              (konto.losen_hash("gammal-hemlig-fras"), uid))
    c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('annan-enhet', ?, '2026-11-13T07:00:00', '2026-11-13T07:00:00')", (uid,))
    c.commit()
    assert BeautifulSoup(client.get("/mitt-konto").text, "html.parser").select_one("#losenord form[hx-post='/api/konto/nytt-losenord'] input[type=password][name=nuvarande]")
    r_f = client.post("/api/konto/nytt-losenord", data={"nuvarande": "fel"}, headers=_cid(client))
    assert r_f.status_code == 400 and r_f.headers.get("X-Fel-Falt") == "nuvarande"
    r_ok = client.post("/api/konto/nytt-losenord", data={"nuvarande": "gammal-hemlig-fras"}, headers=_cid(client))
    assert r_ok.status_code == 200 and r_ok.headers.get("Cache-Control") == "no-store" and r_ok.headers.get("X-Ingen-Omladdning") == "1"
    nytt = BeautifulSoup(r_ok.text, "html.parser").select_one("#nytt-losenord").get_text(strip=True)
    hash_ = c.execute("SELECT losen_hash FROM anvandare WHERE id = ?", (uid,)).fetchone()[0]
    assert len(nytt.split(konto.SKILJARE)) == konto.ANTAL_ORD and konto.stammer_losenord(nytt, hash_) and not konto.stammer_losenord("gammal-hemlig-fras", hash_)
    assert c.execute("SELECT COUNT(*) FROM session WHERE id_hash = 'annan-enhet'").fetchone()[0] == 0 and client.get("/mitt-konto").status_code == 200
    rad = c.execute("SELECT * FROM audit_logg WHERE atgard = 'LOSENORD_BYTT' ORDER BY id DESC LIMIT 1").fetchone()
    assert rad and nytt not in " ".join(str(x) for x in rad) and "Bo" not in " ".join(str(x) for x in rad)
    logga_in(client, "REVISOR")
    s_r = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert not s_r.select_one("#losenord form") and "inget lösenord" in s_r.select_one("#losenord").get_text()
    client.cookies.clear()
    assert client.post("/api/konto/nytt-losenord", data={"nuvarande": nytt}).status_code in (401, 403)

    # S5e: systemadminens Idag (med punkter + när systemet är i ordning; registratorn ser inte #fas-system).
    monkeypatch.delenv("DIARIUM_SMTP_HOST", raising=False)
    c.execute("INSERT INTO anvandare (namn, roll, aktiv, epost, losen_hash) VALUES ('Ny Person', 'ADMIN', 1, 'ny@example.se', 'x')")
    c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', '2026-01-01T00:00:00+00:00')")
    c.commit(); c.close()
    logga_in(client, "SYSADMIN")
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    sys_ = ag.find(id="fas-system")
    lankar = {a["href"] for a in sys_.select("a")}
    assert {"/installningar#epost", "/sakerhetskopia", "/installningar#anvandare-sektion", "/installningar#grupp-ai"} <= lankar
    assert "1 konto är inte aktiverat" in ag.get_text(" ", strip=True) and "AI-stödet har inte hört av sig" in ag.get_text(" ", strip=True) and ag.select(".fasflode")
    logga_in(client, "ADMIN")
    ag_a = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert ag_a.find(id="fas-system") is None and ag_a.select(".fasflode")
    monkeypatch.setattr(guide, "system_punkter", lambda conn, now=None: [])
    logga_in(client, "SYSADMIN")
    assert "Systemet är i ordning" in BeautifulSoup(client.get("/").text, "html.parser").find(id="fas-system").get_text(" ", strip=True)


def test_s5f_stickprov_en_handling_i_taget_och_s6_demo_lank(env, monkeypatch):
    """S5f (revisorns stickprov en handling i taget) och S6 (demo utan e-post visar portlänken på sidan)."""
    client, _ = env
    logga_in(client, "REVISOR")
    bas = "/granskning?fran=2020-01-01&till=2030-12-31&antal=3&seed=7"
    s = BeautifulSoup(client.get(bas).text, "html.parser")
    assert len(s.select("#stickprov-lista tbody tr")) == 3 and len(s.select("section.granskning-item")) == 1
    item = s.select_one("section.granskning-item")
    assert "Handling 1 av 3" in item.get_text(" ", strip=True)
    nav = {a.get_text(strip=True): a["href"] for a in item.select("nav.stickprov-nav a")}
    assert "Föregående" not in nav and "nr=2" in nav["Nästa"] and "seed=7" in nav["Nästa"]
    falt = {i["name"]: i.get("value", "") for i in item.select("form.granskning-checklista input[type=hidden]")}
    assert falt["fran"] == "2020-01-01" and falt["antal"] == "3" and falt["nr"] == "1"
    nasta = client.post("/granskning/spara", data={**falt, "check_1": "OK", "kommentar": ""}, headers=_h(client), follow_redirects=False).headers.get("HX-Redirect", "")
    assert all(k in nasta for k in ("nr=2", "seed=7", "fran=2020-01-01", "antal=3"))
    s2 = BeautifulSoup(client.get(nasta).text, "html.parser")
    assert "Handling 2 av 3" in s2.select_one("section.granskning-item").get_text(" ", strip=True)
    nav2 = {a.get_text(strip=True): a["href"] for a in s2.select("section.granskning-item nav.stickprov-nav a")}
    assert "nr=1" in nav2["Föregående"] and "nr=3" in nav2["Nästa"]
    rader_ = s2.select("#stickprov-lista tbody tr")
    assert "Bedömd" in rader_[0].get_text() and "Bedömd" not in rader_[1].get_text() and rader_[1].get("aria-current") == "true"
    assert "Handling 2 av 3" in BeautifulSoup(client.get(bas).text, "html.parser").select_one("section.granskning-item").get_text(" ", strip=True)

    # S6: demo utan e-post visar portlänken på sidan; drift ger 503.
    client.cookies.clear()
    monkeypatch.setattr("diarium.epost.installd", lambda: False)
    data = {"epost": "ola.idrott@skola.se", "val": "elev"}
    monkeypatch.delenv("DIARIUM_DEMO", raising=False)
    r503 = client.post("/lamna-in/porten", data=data)
    assert r503.status_code == 503 and not BeautifulSoup(r503.text, "html.parser").select_one("a#porten-demo-lank")
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    r_demo = client.post("/lamna-in/porten", data=data)
    assert r_demo.status_code == 200
    s_d = BeautifulSoup(r_demo.text, "html.parser")
    a = s_d.select_one("a#porten-demo-lank")
    assert a and a["href"].startswith("/lamna-in/oppna/") and "e-post" in s_d.find(id="porten-skickat").get_text(" ", strip=True)
    assert client.get(a["href"]).status_code == 200
    assert client.post(a["href"], follow_redirects=False).status_code == 303 and client.cookies.get("lamna_in")
    r_anm = client.post("/anmal", data={**data, "lost": "Vet inte", "allvar": "VET_INTE",
                                        "uppfoljning": (date.today() + timedelta(days=14)).isoformat(),
                                        "vad": "En elev blev kallad fula ord i omklädningsrummet av två elever."}, follow_redirects=False)
    assert r_anm.status_code == 303 and r_anm.headers["location"].startswith("/anmal/bekrafta/")
    assert client.get(r_anm.headers["location"]).status_code == 200
