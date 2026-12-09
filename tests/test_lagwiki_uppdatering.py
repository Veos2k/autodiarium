"""Gate (senior): lagwikin hålls aktuell (önskemål från användaren 2026-09-28).

Lagtexten hämtas bara över HTTPS från riksdagen.se och EU:s publikationsbyrå. Ändras en paragraf som en sida bygger
på, blir det ett förslag med AI-stödets utkast. Inget ändras i wikin förrän registratorn godkänner."""
from datetime import datetime, timezone

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_paragrafer_och_skillnad():
    from diarium import lagkallor as lk
    al = lk.baslinje("arkivlag")
    p = lk.paragrafer(al)
    assert "6" in p and "2 a" in p and p["6"].startswith("6 §")
    sl = lk.paragrafer(lk.baslinje("skollag"))
    assert "29:16 f" in sl
    ny = al.replace("Varje myndighet ska", "Varje myndighet och huvudman ska", 1)
    andrat = [a["paragraf"] for a in lk.andrade_paragrafer(al, ny)]
    assert andrat and all(k in p for k in andrat)


def test_bara_https_fran_tillatna_vardar():
    from diarium import lagkallor as lk
    for url in ("http://data.riksdagen.se/dokument/sfs-1990-782.text", "https://example.com/lag.txt",
                "https://data.riksdagen.se.example.com/x"):
        with pytest.raises(ValueError):
            lk._hamta_riktigt(url)


# En EU-akt som publikationsbyrån skickar den (XHTML, konsoliderad version med ändringsmarkörer), förkortad.
EU_XHTML = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" lang="sv"><head>
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8"/><title>02016R0679-20160504</title>
<link rel="stylesheet" type="text/css" href="CONS_ELI.css"/>
<script type="text/javascript">var a = "<p>Artikel 99</p>";</script><style>p.ti-art { font-weight: bold }</style>
</head><body><div class="eli-container">
<!-- Konsoliderad text -->
<p class="modref"><a href="#M1">&#9660;B</a></p>
<p class="title-doc-first">EUROPAPARLAMENTETS OCH R&Aring;DETS F&Ouml;RORDNING (EU) 2016/679</p>
<p class="normal">med beaktande av Europeiska ekonomiska och sociala kommitt&eacute;ns yttrande
<a id="ntc1" href="#ntr1"><span class="oj-super">1</span></a>,</p>
<div class="eli-subdivision" id="art_16"><p class="ti-art" id="d1e1">Artikel 16</p>
<p class="sti-art">R&auml;tt till r&auml;ttelse</p>
<p class="norm">Den registrerade ska ha r&auml;tt att av den personuppgiftsansvarige utan on&ouml;digt dr&ouml;jsm&aring;l f&aring; felaktiga personuppgifter r&auml;ttade.</p></div>
<div class="eli-subdivision" id="art_17"><p class="ti-art">Artikel 17</p>
<p class="sti-art">R&auml;tt till radering (&#8221;r&auml;tten att bli bortgl&ouml;md&#8221;)</p>
<div class="norm"><span class="no-parag">1.&#160;&#160;&#160;</span><div class="inline-element">
<p class="norm">Den registrerade ska ha r&auml;tt att &mdash; utan on&ouml;digt dr&ouml;jsm&aring;l &mdash; f&aring; sina personuppgifter raderade:</p>
<table width="100%"><tr><td valign="top"><p class="normal">a)</p></td><td><p class="normal">Personuppgifterna &auml;r inte l&auml;ngre n&ouml;dv&auml;ndiga &lt;se artikel 5&gt; &amp; liknande.</p></td></tr></table>
<p class="modref"><a>&#9658;M1</a> <span class="boldface">Ny lydelse</span> <a>&#9668;</a></p>
</div></div></div>
<p class="note"><span class="oj-note-tag">(<a id="ntr1" href="#ntc1">1</a>)</span>&nbsp;EUT C 229, 31.7.2012, s. 90.</p>
</div></body></html>"""


def test_eu_xhtml_ger_samma_text_som_baslinjerna():
    """Baslinjerna i docs/lagkallor gjordes med BeautifulSoup. Texten ur HTML måste bli exakt densamma, annars
    ser alla artiklar ändrade ut vid nästa kontroll. Programmet använder inte BeautifulSoup (bara testerna gör det)."""
    from diarium import lagkallor as lk
    text = lk.html_till_text(EU_XHTML)
    assert text == BeautifulSoup(EU_XHTML, "html.parser").get_text("\n")
    assert "Artikel 99" not in text and "font-weight" not in text and "Konsoliderad text" not in text
    art = lk.paragrafer(text, eu=True)
    assert set(art) >= {"inledning", "art 16", "art 17"}
    assert art["art 17"].startswith("Artikel 17\nRätt till radering (”rätten att bli bortglömd”)")
    assert "<se artikel 5> & liknande." in art["art 17"] and "Ny lydelse" in art["art 17"]
    assert "►" not in art["art 17"] and "◄" not in art["art 17"], "EU:s ändringsmarkörer är inte lagtext"


def test_samma_text_som_beautifulsoup_for_blandad_html():
    """Slumpade dokument med det som kan finnas i en sida: teckenreferenser (också trasiga), kommentarer, CDATA,
    skript, pre och textarea, taggar som inte stängs och sluttaggar utan början."""
    import random
    from diarium import lagkallor as lk
    delar = ["Artikel 17", " ", "\n", "  \n ", "&amp;", "&nbsp;", "&lt;x&gt;", "&okand;", "&copy", "&#169;", "&#x2014;",
             "&#150;", "&#0;", "&#65Den", "&#x41g", "x < y", "<!-- k -->", "<![CDATA[ rå ]]>", "<!DOCTYPE html>",
             "<?xml version='1.0'?>", "</p>", "</nosuch>", "<br>", "<br/>", "<img src='x'>", "<span/>"]
    taggar = ["p", "div", "span", "pre", "textarea", "script", "style", "template", "rt", "title", "td", "b"]

    def dok(r, djup=0):
        ut = []
        for _ in range(r.randint(1, 6)):
            if r.random() < 0.6 or djup > 3:
                ut.append(r.choice(delar))
            else:
                t = r.choice(taggar)
                ut.append(f"<{t} class='a &amp; b'>{dok(r, djup + 1)}" + (f"</{t}>" if r.random() < 0.8 else ""))
        return "".join(ut)

    import warnings
    warnings.filterwarnings("ignore")
    for i in range(3000):
        h = dok(random.Random(i))
        assert lk.html_till_text(h) == BeautifulSoup(h, "html.parser").get_text("\n"), h


def test_hamtad_xhtml_blir_text(monkeypatch):
    """Hela vägen: ett HTTPS-svar med XHTML från publikationsbyrån blir text."""
    import httpx
    from diarium import lagkallor as lk
    riktig = httpx.Client

    def svar(request):
        assert request.url.host == "publications.europa.eu"
        return httpx.Response(200, headers={"content-type": "application/xhtml+xml;charset=UTF-8"},
                              content=EU_XHTML.encode("utf-8"))
    monkeypatch.setattr(httpx, "Client", lambda **kw: riktig(transport=httpx.MockTransport(svar), **kw))
    text = lk._hamta_riktigt("https://publications.europa.eu/resource/celex/02016R0679-20160504")
    assert text == lk.html_till_text(EU_XHTML) and "Artikel 17" in text and "<p" not in text


def test_andring_blir_forslag_och_godkanns(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    from diarium import lagkallor as lk
    al = lk.baslinje("arkivlag")
    sexan = lk.paragrafer(al)["6"]
    ny_al = al.replace(sexan.splitlines()[0], sexan.splitlines()[0] + " Arkivet ska också vara digitalt.", 1)
    riktig = lk.HAMTA
    monkeypatch.setattr(lk, "HAMTA", lambda url: ny_al if "1990-782" in url else riktig(url))
    r = client.post("/api/lagwiki/kontrollera", headers=_h(client))
    assert r.status_code == 200
    s = BeautifulSoup(client.get("/installningar/lagwiki").text, "html.parser")
    assert "Ändrad" in s.select_one("#lage").get_text()
    f = s.select_one("#forslag article")
    assert f and "Arkivlagen" in f.get_text() and "Arkivet ska också vara digitalt." in f.get_text()
    fid = int(f["id"][1:])
    # Inget ändras förrän registratorn godkänner.
    assert "Arkivet ska också vara digitalt" not in client.get("/wiki/arkivlagen").text
    text = f.select_one("textarea").get_text() + "\n\nArkivet ska också vara digitalt (ny text)."
    assert client.post(f"/api/lagwiki/forslag/{fid}/godkann", data={"text": text}, headers=_h(client)).status_code == 200
    w = BeautifulSoup(client.get("/wiki/arkivlagen").text, "html.parser").get_text()
    assert "Arkivet ska också vara digitalt (ny text)." in w and "uppdaterades efter en lagändring" in w
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'lagwiki' AND tabell = 'wiki'") == 1
    # Inställningarna visar läget.
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one("#lagwiki a[href='/installningar/lagwiki']")


def test_oforandrad_lagtext_ger_inga_forslag(env):
    client, db = env
    logga_in(client, "ADMIN")
    client.post("/api/lagwiki/kontrollera", headers=_h(client))
    assert rader(db, "SELECT COUNT(*) FROM wiki_forslag") == 0
    s = BeautifulSoup(client.get("/installningar/lagwiki").text, "html.parser")
    assert "Oförändrad" in s.select_one("#lage").get_text() and "Inga sidor behöver uppdateras" in s.get_text()


def test_schemat(env):
    _, db = env
    from diarium import lagkallor as lk
    from diarium.db import connect
    c = connect(db)
    lk.forbered(c)
    jan, mars = datetime(2028, 1, 10, tzinfo=timezone.utc), datetime(2028, 3, 10, tzinfo=timezone.utc)
    assert lk.dags(c, jan) and not lk.dags(c, mars)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lagwiki_senast_koll', '2028-01-05T10:00:00Z')")
    assert not lk.dags(c, jan), "en gång per år"
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lagwiki_intervall', 'HALVAR')")
    assert lk.dags(c, datetime(2028, 7, 3, tzinfo=timezone.utc))
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lagwiki_intervall', 'AV')")
    assert not lk.dags(c, datetime(2029, 1, 3, tzinfo=timezone.utc))
    c.close()



def test_eu_senaste_konsoliderade_version(monkeypatch):
    """EU-ändringar: den senaste konsoliderade versionen (med alla ändrande akter införda) hämtas, inte grundakten."""
    from diarium import lagkallor as lk
    svar = {"cons": [{"celex": "02024R1689-20240712", "date": "2024-07-12"}, {"celex": "02024R1689-20260727", "date": "2026-07-27"},
                     {"celex": "02024R1689-20990101", "date": "2099-01-01"}, {"celex": "02016L0797-20260802", "date": "2026-08-02"}],
            "amends": [{"celex": "32026R1744"}]}
    monkeypatch.setattr(lk, "FRAGA", lambda q: svar["amends"] if "amends" in q else svar["cons"])
    kc, datum, andrande = lk.eu_senaste("32024R1689", idag="2026-09-28")
    assert kc == "02024R1689-20260727" and datum == "2026-07-27" and andrande == ["32026R1744"]
    with pytest.raises(ValueError):
        lk.eu_senaste('32024R1689") } DROP')
    monkeypatch.setattr(lk, "FRAGA", lambda q: [])
    assert lk.eu_senaste("32024R1689") is None


def test_eu_andring_blir_forslag(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    from diarium import lagkallor as lk
    from diarium.db import connect
    bas = lk.baslinje("aiakt")
    c = connect(db)
    lk.forbered(c)
    with c:  # förra kontrollen: grundakten
        c.execute("INSERT INTO lagkalla (kalla, text, sha256, andrad_tom, hamtad_at) VALUES ('aiakt', ?, ?, '', '2026-01-10T10:00:00Z')",
                  (bas, lk._sha(bas)))
    c.close()
    art4 = lk.paragrafer(bas, True)["art 4"]
    ny = bas.replace(art4.splitlines()[-1], art4.splitlines()[-1] + " Ändrad genom förordning 2026/1744.", 1)
    monkeypatch.setattr(lk, "FRAGA", lambda q: [{"celex": "32026R1744"}] if "amends" in q else
                        [{"celex": "02024R1689-20260727", "date": "2026-07-27"}])
    riktig = lk.HAMTA
    monkeypatch.setattr(lk, "HAMTA", lambda url: ny if url.endswith("02024R1689-20260727") else riktig(url))
    client.post("/api/lagwiki/kontrollera", headers=_h(client))
    s = BeautifulSoup(client.get("/installningar/lagwiki").text, "html.parser")
    lage = s.select_one("#lage").get_text(" ", strip=True)
    assert "konsoliderad 2026-07-27, ändrad genom 32026R1744" in lage
    f = s.select_one("#forslag article")
    assert f and "AI-förordningen" in f.get_text() and "art 4" in f.get_text()


def test_avgiftsforordningen_for_skolor_finns_och_bevakas():
    """Användaren 2026-12-09: förordning (2026:1760) ska finnas i docs/lagkallor. Den bevakas som de andra lagarna, så
    att en ändring syns vid den årliga lagkontrollen (wikin, beslut_avgift och beslut_avgifter bygger på 2 och 4 §§)."""
    from diarium import lagkallor as lk
    text = lk.baslinje("avgift_skola")
    assert text.startswith("Förordning (2026:1760) om avgifter för utlämnande av allmänna handlingar")
    p = lk.paragrafer(text)
    assert "Skatteverket" in p["4"] and "30 dagar" in p["4"]
    assert lk.KALLOR["avgift_skola"]["url"] == "https://data.riksdagen.se/dokument/sfs-2026-1760.text"
