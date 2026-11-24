"""Sex beslut från UX-svepet (docs/plan/2026-11-13_sex_beslut.md)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _cid(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


# ---------------------------------------------------------------- S4: förklaring i stället för tyst omdirigering

def test_s4_eht_och_huvudman_far_en_forklaring_pa_andras_sidor(env):
    client, db = env
    for roll, start, text in (("EHT", "/eht", "Elevhälsoteamet arbetar i Elevärenden"),
                              ("HUVUDMAN", "/huvudman", "Huvudman arbetar på sin egen sida")):
        logga_in(client, roll)
        # Startsidan leder fortfarande till rollens egen startsida.
        r = client.get("/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == start, roll
        for vag in ("/sok", "/installningar", "/kalendarium"):
            r = client.get(vag, follow_redirects=False, headers={"accept": "text/html"})
            assert r.status_code == 403, (roll, vag, r.status_code)
            soup = BeautifulSoup(r.text, "html.parser")
            assert text in soup.get_text(" ", strip=True), (roll, vag)
            assert soup.find("a", href="/"), (roll, vag)
        # API-anrop: 403 som förut.
        assert client.get("/api/sok?q=x").status_code in (403, 404), roll
    # Negativt: registratorn ser sidorna som vanligt.
    logga_in(client, "ADMIN")
    assert client.get("/sok").status_code == 200


# ---------------------------------------------------------------- S1: rektorn skriver planen mot kränkande behandling

def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def test_s1_rektorn_skriver_och_registrerar_planen(env):
    client, db = env
    from test_ui_flows import rader
    logga_in(client, "BESLUTSFATTARE")
    # Idag: planen saknas, och rektorn har en punkt som leder till sidan där den skrivs.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    punkt = s.find(id="att-gora").find("a", href="/installningar/styrdokument/plan_krankande")
    assert punkt and "plan mot kränkande behandling" in punkt.get_text(" ").lower(), s.find(id="att-gora")
    # Sidan för planen säger var den skrivs, inte "Fråga rektorn".
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert "Fråga rektorn" not in s.get_text() and s.find("a", href="/installningar/styrdokument/plan_krankande")
    # Sidan där planen skrivs.
    r = client.get("/installningar/styrdokument/plan_krankande")
    assert r.status_code == 200, r.status_code
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one("#sd-text") and s.find("a", href="/plan-mot-krankande-behandling")
    text = "# Plan mot kränkande behandling\n\nVi förebygger kränkningar med rastvakter och samtal i klasserna."
    r = client.post("/api/styrdokument/plan_krankande/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    s = BeautifulSoup(client.get("/installningar/styrdokument/plan_krankande").text, "html.parser")
    assert s.select_one(f"#underskrift a[href='/api/styrdokument/{sid}/pdf']")
    assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 200
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("plan.jpg", b"\xff\xd8plan", "image/jpeg")},
                    data={"bekraftar": "1"}, headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert "rastvakter" in s.find(id="plan").get_text()
    # Planen gäller: punkten på Idag är borta.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert not s.find(id="att-gora") or not s.find(id="att-gora").find("a", href="/installningar/styrdokument/plan_krankande")
    # Audit-raden har inga namn.
    assert "Bo" not in (rader(db, "SELECT group_concat(COALESCE(orsak, ''), ' ') FROM audit_logg WHERE tabell = 'styrdokument'") or "")


def test_s1_rektorn_far_bara_planen(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/installningar/styrdokument/beslut_gallring").status_code == 403
    assert client.get("/installningar/styrdokument").status_code == 403
    r = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."}, headers=_h(client))
    assert r.status_code == 403
    # Ett utkast av ett annat dokument (registratorns) kan rektorn inte ladda ner, registrera eller ta bort.
    logga_in(client, "ADMIN")
    sid = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."}, headers=_h(client)).json()["id"]
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 403
    assert client.post(f"/api/styrdokument/{sid}/ta-bort", headers=_h(client)).status_code == 403
    # Revisorn och elevhälsan skriver inte planen.
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.get("/installningar/styrdokument/plan_krankande", follow_redirects=False).status_code == 403, roll
        r = client.post("/api/styrdokument/plan_krankande/utkast", data={"text": "# P\n\nx"}, headers=_h(client))
        assert r.status_code == 403, roll
        s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
        assert not s.find("a", href="/installningar/styrdokument/plan_krankande"), roll


# ---------------------------------------------------------------- S2: GDPR-begäran i diarieutdraget

def test_s2_diarieutdraget_visar_inte_vem_som_begar_ut_sina_personuppgifter(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/diarieutdrag.csv")
    assert r.status_code == 200
    rader = [x.split(";") for x in r.text.lstrip("\ufeff").splitlines()]
    gdpr = [x for x in rader if "registerutdrag enligt GDPR" in x[-1]]
    assert gdpr, rader[:3]
    for x in gdpr:
        assert x[4] == "[sekretess]" and x[5] == "[sekretess]", x
    assert "Anders Berg" not in r.text and "anders.berg" not in r.text
    # Andra handlingar visar avsändaren som förut (negativt test: maskningen gäller bara GDPR-ärenden).
    assert any(x[4] not in ("", "[sekretess]") for x in rader[1:] if "GDPR" not in x[-1])
    # Diarieutdraget som läggs i en begäran följer samma regel.
    from diarium.service import diarieutdrag_bygg
    import sqlite3
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    text, _ids = diarieutdrag_bygg(c)
    c.close()
    assert "Anders Berg" not in text and "[sekretess]" in text
    # Registratorns egen sökexport (sok.csv) visar namnet: den är intern.
    assert "Anders Berg" in client.get("/sok.csv").text


# ---------------------------------------------------------------- S3: klagomålet i steg

import pytest  # noqa: E402


@pytest.mark.usefixtures("klagomal_ai")
def test_s3_klagomalet_gar_i_steg_och_avslutas_forst_nar_det_ar_besvarat(env):
    from test_klagomal import _klagomal
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    steg = lambda s, **d: client.post(f"/api/klagomal/{aid}/steg", data={"steg": s, **d}, headers=_cid(client))  # noqa: E731
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    # Bara nästa steg har huvudknappen.
    knappar = s.select(".klagomal-knappar button")
    huvud = [b.get_text(strip=True) for b in knappar if "sekundar" not in (b.get("class") or [])]
    assert huvud == ["Klaganden har fått kvittot"], huvud
    # Beslutet är ett senare steg: stängt, med vilket steg som kommer före.
    beslut = s.select_one("#klagomal-beslut-steg")
    assert beslut is not None and beslut.name == "details" and not beslut.has_attr("open")
    assert "Efter steg 7" in beslut.get_text(" ")
    # Avsluta går inte än: ingen knapp, och servern säger nej.
    avsluta = s.select_one("#avsluta")
    assert not avsluta.select("button") and "när styrelsen har beslutat" in avsluta.get_text(" ")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client))
    assert r.status_code == 409 and "beslutat" in r.json()["detail"]
    # Rektorns tur: frågorna står först och öppna, med knappen som säger att yttrandet är klart.
    assert client.post(f"/api/klagomal/{aid}/fraga", data={"text": "Vilken undervisningstid gäller?"},
                       headers=_cid(client)).status_code == 200
    assert steg("begar_yttrande", yttrande_senast="2027-12-01").status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    kort = s.select("#klagomal > details, #klagomal > section")
    assert kort and kort[0].get("id") == "klagomal-fragor" and kort[0].has_attr("open"), [k.get("id") for k in kort]
    assert "Yttrandet är klart" in kort[0].get_text(" ")
    # Frågorna är ställda till rektorn: rektorn läser i andra person, inte "Rektorns svar" (användaren 2026-11-13).
    # Ändrat medvetet (K1, docs/plan/2026-11-15_huvudmannens_ansvar.md): yttrandet har en egen text, "Ditt yttrande".
    assert [l.get_text(strip=True) for l in kort[0].select("label")] == ["Ditt svar", "Ditt yttrande"]
    assert "Styrelsen har ställt frågorna till dig" in kort[0].get_text(" ") and "rektorn svarar" not in kort[0].get_text(" ")
    assert "Rektorn har lämnat yttrandet" not in s.select_one("#klagomal").get_text(" ")
    lista = s.select_one("ol.klagomal-steg").get_text(" ", strip=True)
    assert "Ditt yttrande till styrelsen du" in lista and "Rektors yttrande" not in lista, lista
    assert "Yttrandet är klart" not in s.select_one(".klagomal-knappar").get_text(" ") if s.select_one(".klagomal-knappar") else True
    assert steg("yttrande", yttrande_text="Undervisningstiden följer timplanen.").status_code == 200  # K1, se ovan
    logga_in(client, "ADMIN")
    assert steg("underlag").status_code == 200
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#klagomal-beslut-steg").has_attr("open")  # nu är det beslutets tur
    assert steg("beslut", beslut_typ="INGA_BRISTER", beslutsform="SAMMANTRADE").status_code == 200  # K4
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client))
    assert r.status_code == 409 and "beskedet" in r.json()["detail"]
    assert steg("aterkoppling").status_code == 200
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    # Ändrat medvetet (KR3, användaren 2026-11-21, docs/plan/2026-11-21_klagomal_vem_markerar.md): styrelsen avslutar
    # klagomålet, så knappen är styrelsens steg i klagomålsrutan. Registratorn för in det åt styrelsen; rutan Avsluta
    # pekar dit och har ingen egen knapp.
    assert not s.select("#avsluta button") and s.select_one('#avsluta a[href="#klagomal-avsluta"]')
    assert s.select_one("#klagomal-avsluta button")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client))
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- S5a: ett verb i steget Skicka

def test_s5a_steget_skicka_har_ett_verb(env):
    from test_utlamning import _beslutad, _satt, _post
    client, db = env
    bid = _beslutad(client, db)
    _satt(db, "UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'Lisa Holm <lisa@example.se>' WHERE id = ?", bid)
    logga_in(client, "ADMIN")
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    form = nu.find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"})
    # Ingen e-postserver: du sparar och skickar själv. Knappen säger att begäran avslutas.
    assert [b.get_text(strip=True) for b in form.select("button[type=submit]")] == ["Spara och avsluta"]
    assert "Markera som skickad" in nu.get_text() and "expedier" not in nu.get_text().lower()
    text = form.find("textarea", attrs={"name": "text"}).get_text()
    assert _post(client, f"/api/begaran/{bid}/skicka", {"text": text}).status_code == 200
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    main = s.find("main").get_text(" ", strip=True)
    # Ändrat medvetet (genomgången 2026-11-15, B8): utan e-postserver har diariet inte skickat svaret. Sidan sa
    # "Svaret skickades" och direkt under "Diariet har inte skickat det".
    assert "Begäran är klar. Svaret sparades" in main and "Diariet har inte skickat det." in main, main[:600]
    assert "Svaret skickades" not in main and "expedier" not in main.lower(), main[:600]


# ---------------------------------------------------------------- S5b: nytt lösenord på Mitt konto

def test_s5b_nytt_losenord_pa_mitt_konto(env):
    import sqlite3
    from diarium import konto
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    c = sqlite3.connect(db)
    uid = c.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()[0]
    # Ett vanligt konto: lösenord och bekräftad e-post (så som efter länken i mejlet, konto.visa_losenord).
    c.execute("UPDATE anvandare SET losen_hash = ?, epost_verifierad_at = '2026-11-01T08:00:00', "
              "aktiverad_at = '2026-11-01T08:00:00' WHERE id = ?",
              (konto.losen_hash("gammal-hemlig-fras"), uid))
    # En annan inloggning för samma person, som ska avslutas.
    c.execute("INSERT INTO session (id_hash, anvandare_id, skapad_at, senast_at) VALUES ('annan-enhet', ?, "
              "'2026-11-13T07:00:00', '2026-11-13T07:00:00')", (uid,))
    c.commit()
    r = client.get("/mitt-konto")
    s = BeautifulSoup(r.text, "html.parser")
    form = s.select_one("#losenord form[hx-post='/api/konto/nytt-losenord']")
    assert form and form.select_one("input[type=password][name=nuvarande]"), (r.status_code, str(r.url), r.text[:300])
    # Fel lösenord: 400 som pekar på fältet, inget byte.
    r = client.post("/api/konto/nytt-losenord", data={"nuvarande": "fel"}, headers=_cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "nuvarande"
    r = client.post("/api/konto/nytt-losenord", data={"nuvarande": "gammal-hemlig-fras"}, headers=_cid(client))
    assert r.status_code == 200, r.text
    assert r.headers.get("Cache-Control") == "no-store"
    # Sidan laddas inte om efteråt (app.js): annars försvinner lösenordet innan personen hinner läsa det.
    assert r.headers.get("X-Ingen-Omladdning") == "1"
    nytt = BeautifulSoup(r.text, "html.parser").select_one("#nytt-losenord").get_text(strip=True)
    assert len(nytt.split(konto.SKILJARE)) == konto.ANTAL_ORD
    hash_ = c.execute("SELECT losen_hash FROM anvandare WHERE id = ?", (uid,)).fetchone()[0]
    assert konto.stammer_losenord(nytt, hash_) and not konto.stammer_losenord("gammal-hemlig-fras", hash_)
    # Den andra inloggningen är avslutad; den här fortsätter.
    assert c.execute("SELECT COUNT(*) FROM session WHERE id_hash = 'annan-enhet'").fetchone()[0] == 0
    assert client.get("/mitt-konto").status_code == 200
    # Loggen: bytet, utan namn och utan lösenord.
    rad = c.execute("SELECT * FROM audit_logg WHERE atgard = 'LOSENORD_BYTT' ORDER BY id DESC LIMIT 1").fetchone()
    assert rad is not None and nytt not in " ".join(str(x) for x in rad) and "Bo" not in " ".join(str(x) for x in rad)
    c.close()
    # Ett konto utan lösenord (demo, kod) ser ingen ruta att fylla i.
    logga_in(client, "REVISOR")
    s = BeautifulSoup(client.get("/mitt-konto").text, "html.parser")
    assert not s.select_one("#losenord form") and "inget lösenord" in s.select_one("#losenord").get_text()
    # Utan inloggning: inget byte.
    client.cookies.clear()
    assert client.post("/api/konto/nytt-losenord", data={"nuvarande": nytt}).status_code in (401, 403)


# ---------------------------------------------------------------- S5c: handbok för elevhälsan och huvudmannen

def test_s5c_elevhalsan_och_huvudmannen_har_en_egen_handbok(env):
    client, db = env
    for roll, namn, rubrik, annan in (("EHT", "eht", "Handbok för elevhälsan", "huvudman"),
                                      ("HUVUDMAN", "huvudman", "Handbok för huvudman", "eht")):
        logga_in(client, roll)
        s = BeautifulSoup(client.get("/" if roll == "EHT" else "/huvudman").text, "html.parser")
        assert s.select_one('nav a[href="/hjalp"]'), roll  # Hjälp i menyn
        r = client.get("/hjalp", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == f"/hjalp/handbok/{namn}", roll
        s = BeautifulSoup(client.get(f"/hjalp/handbok/{namn}").text, "html.parser")
        assert rubrik in s.get_text(" "), roll
        # Tillbaka leder till startsidan: /hjalp skickar ju hit igen.
        assert s.select_one("a.tillbaka-lank")["href"] == ("/eht" if roll == "EHT" else "/huvudman"), roll
        # Länkarna i handboken fungerar för rollen.
        for a in s.select("main a[href^='/']"):
            href = a["href"].split("#")[0]
            if href.startswith(("/hjalp", "/static")) or not href:
                continue
            assert client.get(href, follow_redirects=False).status_code in (200, 303), (roll, href)
        # Bara den egna handboken.
        for vag in (f"/hjalp/handbok/{annan}", "/hjalp/handbok/admin"):
            assert client.get(vag, follow_redirects=False).status_code == 403, (roll, vag)
    # Registratorn ser båda i listan.
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/hjalp").text, "html.parser")
    for namn in ("eht", "huvudman"):
        assert s.select_one(f'a[href="/hjalp/handbok/{namn}"]'), namn


# ---------------------------------------------------------------- S5d: sök i sammansatta ord

def _pdf_handling(client, text, beskrivning):
    import fitz
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    r = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD"},
                    files=[("filer", ("p.pdf", d.tobytes(), "application/pdf"))], headers=_cid(client), follow_redirects=False)
    hid = r.json()["nya"][0]
    r = client.post(f"/api/handlingar/{hid}?godkann=1", data={
        "beskrivning": beskrivning, "riktning": "UPPRATTAD", "allman_status": "ALLMAN", "process_kod": "9.9",
        "kanal": "EGEN", "datum": "2026-09-01T10:00"}, headers=_cid(client), follow_redirects=False)
    assert r.status_code in (200, 303), r.text
    return hid


def _traffar(client, q):
    s = BeautifulSoup(client.get("/sok", params={"q": q}).text, "html.parser")
    return {int(a["href"].rsplit("/", 1)[1]) for a in s.select('main a[href^="/handlingar/"]')
            if a["href"].rsplit("/", 1)[1].isdigit()}


def test_s5d_sok_hittar_delar_av_sammansatta_ord(env):
    client, db = env
    logga_in(client, "ADMIN")
    a = _pdf_handling(client, "Kvartalets styrelseprotokoll fran mars.", "Handling A om kvartalet")
    b = _pdf_handling(client, "Mote i styrelsen. Protokoll fort av sekreteraren.", "Handling B om mötet")
    c = _pdf_handling(client, "Styrelsen har ett nytt kontor.", "Handling C")
    # Ett ord som är del av ett längre ord hittar det längre ordet.
    t = _traffar(client, "protokoll")
    assert a in t and b in t and c not in t, t
    # Ett sammansatt ord hittar sina delar när båda finns i samma handling.
    t = _traffar(client, "styrelseprotokoll")
    assert a in t and b in t and c not in t, t
    # Korta ord utökas inte: "tor" hittar inte "kontor" (bara ord som börjar på "tor").
    assert c not in _traffar(client, "tor")


# ---------------------------------------------------------------- S5e: systemadministratörens Idag

def test_s5e_systemadmin_ser_systemets_punkter_inte_registratorns(env, monkeypatch):
    client, db = env
    for k in ("DIARIUM_SMTP_HOST",):
        monkeypatch.delenv(k, raising=False)
    con = sqlite3.connect(db)
    # Ett konto som har fått länken men inte hämtat lösenordet, och AI-stödet som har varit tyst länge.
    con.execute("INSERT INTO anvandare (namn, roll, aktiv, epost) VALUES ('Ny Person', 'ADMIN', 1, 'ny@example.se')")
    nid = con.execute("SELECT max(id) FROM anvandare").fetchone()[0]
    con.execute("UPDATE anvandare SET losen_hash = 'x' WHERE id = ?", (nid,))
    con.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', '2026-01-01T00:00:00+00:00')")
    con.commit(); con.close()
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    ag = s.find(id="att-gora")
    txt = ag.get_text(" ", strip=True)
    sys_ = ag.find(id="fas-system")
    assert sys_, txt[:400]
    lankar = {a["href"] for a in sys_.select("a")}
    assert "/installningar#epost" in lankar and "/sakerhetskopia" in lankar, lankar
    assert "/installningar#anvandare-sektion" in lankar and "/installningar#grupp-ai" in lankar, lankar
    assert "1 konto är inte aktiverat" in txt and "AI-stödet har inte hört av sig" in txt, txt
    # Ändrat medvetet (P2-IMP-03): i en liten skola har systemadmin ofta dubbelroll som registrator och ser därför
    # både Systemet (#fas-system) och arbetets fyra steg (1-2-3-4) på Idag.
    assert ag.select(".fasflode")
    # Registratorn ser inte systemets punkter.
    logga_in(client, "ADMIN")
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert ag.find(id="fas-system") is None and ag.select(".fasflode")


def test_s5e_systemet_i_ordning(env, monkeypatch):
    client, db = env
    from diarium import guide
    monkeypatch.setattr(guide, "system_punkter", lambda conn, now=None: [])
    logga_in(client, "SYSADMIN")
    ag = BeautifulSoup(client.get("/").text, "html.parser").find(id="att-gora")
    assert "Systemet är i ordning" in ag.find(id="fas-system").get_text(" ", strip=True)


# ---------------------------------------------------------------- S5f: revisorns stickprov, en handling i taget

def test_s5f_stickprovet_granskas_en_handling_i_taget(env):
    client, db = env
    logga_in(client, "REVISOR")
    bas = "/granskning?fran=2020-01-01&till=2030-12-31&antal=3&seed=7"
    s = BeautifulSoup(client.get(bas).text, "html.parser")
    # Listan visar alla tre; granskningen visar en handling.
    rader = s.select("#stickprov-lista tbody tr")
    assert len(rader) == 3
    assert len(s.select("section.granskning-item")) == 1
    item = s.select_one("section.granskning-item")
    assert "Handling 1 av 3" in item.get_text(" ", strip=True)
    nav = {a.get_text(strip=True): a["href"] for a in item.select("nav.stickprov-nav a")}
    assert "Föregående" not in nav and "nr=2" in nav["Nästa"] and "seed=7" in nav["Nästa"], nav
    form = item.select_one("form.granskning-checklista")
    falt = {i["name"]: i.get("value", "") for i in form.select("input[type=hidden]")}
    assert falt["fran"] == "2020-01-01" and falt["antal"] == "3" and falt["nr"] == "1", falt
    # Spara: nästa handling i samma stickprov (samma period, antal och seed).
    r = client.post("/granskning/spara", data={**falt, "check_1": "OK", "kommentar": ""},
                    headers={**_cid(client), "HX-Request": "true"}, follow_redirects=False)
    nasta = r.headers.get("HX-Redirect", "")
    assert "nr=2" in nasta and "seed=7" in nasta and "fran=2020-01-01" in nasta and "antal=3" in nasta, nasta
    s = BeautifulSoup(client.get(nasta).text, "html.parser")
    item = s.select_one("section.granskning-item")
    assert "Handling 2 av 3" in item.get_text(" ", strip=True)
    nav = {a.get_text(strip=True): a["href"] for a in item.select("nav.stickprov-nav a")}
    assert "nr=1" in nav["Föregående"] and "nr=3" in nav["Nästa"], nav
    rader = s.select("#stickprov-lista tbody tr")
    assert "Bedömd" in rader[0].get_text(" ", strip=True) and "Bedömd" not in rader[1].get_text(" ", strip=True)
    assert rader[1].get("aria-current") == "true"
    # Utan nr börjar sidan på den första som inte är bedömd.
    s = BeautifulSoup(client.get(bas).text, "html.parser")
    assert "Handling 2 av 3" in s.select_one("section.granskning-item").get_text(" ", strip=True)


# ---------------------------------------------------------------- S6: anmälan i demon utan e-postserver

def test_s6_demon_utan_epost_visar_lanken_pa_sidan(env, monkeypatch):
    """Ändrat medvetet (2026-11-19, P3 och P5 i docs/plan/2026-11-19_porten.md): e-posten bekräftas nu i porten, före
    formuläret, och anmälan har inget eget mejl med en länk. Därför prövas S6 i porten: i demon står länken på sidan."""
    client, db = env
    monkeypatch.setattr("diarium.epost.installd", lambda: False)
    data = {"epost": "ola.idrott@skola.se", "val": "elev"}
    # I drift: utan e-post går det inte (som förut).
    monkeypatch.delenv("DIARIUM_DEMO", raising=False)
    r = client.post("/lamna-in/porten", data=data)
    assert r.status_code == 503 and not BeautifulSoup(r.text, "html.parser").select_one("a#porten-demo-lank")
    # I demon: länken står på sidan, med texten att den annars kommer med e-post.
    monkeypatch.setenv("DIARIUM_DEMO", "1")
    r = client.post("/lamna-in/porten", data=data)
    assert r.status_code == 200, r.text[:300]
    s = BeautifulSoup(r.text, "html.parser")
    a = s.select_one("a#porten-demo-lank")
    assert a and a["href"].startswith("/lamna-in/oppna/"), r.text[:500]
    assert "e-post" in s.find(id="porten-skickat").get_text(" ", strip=True)
    assert client.get(a["href"]).status_code == 200
    # Knappen öppnar sidan, och formuläret leder sedan direkt till sidan där anmälaren skickar.
    r = client.post(a["href"], follow_redirects=False)
    assert r.status_code == 303 and client.cookies.get("lamna_in")
    r = client.post("/anmal", data={**data, "lost": "Vet inte", "allvar": "VET_INTE",
                                    "uppfoljning": (__import__("datetime").date.today()
                                                    + __import__("datetime").timedelta(days=14)).isoformat(),
                                    "vad": "En elev blev kallad fula ord i omklädningsrummet av två elever."},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/anmal/bekrafta/")
    assert client.get(r.headers["location"]).status_code == 200
