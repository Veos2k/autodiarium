"""Gate (senior): delegationsflödet över flera år. Ett långt scenario genom de riktiga endpointsen, med full kontroll av tillståndet
efter varje steg: vem som får besluta, högst ett gällande delegationsbeslut, status på alla rader, ärende och handling för varje
registrerat beslut, loggen, notiserna och PDF:erna (namn, kontrollkod och sidfot på varje sida).

Modellen i Scen är skriven för hand och oberoende av delegation.py: den håller reda på vad som ska gälla efter varje steg.
"""
import json
import re
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

from test_begaran_ko import _post, _klient
from test_delegation import _avregistrera, _signerad, _utkast, _ladda_upp
from test_ui_flows import env, logga_in  # noqa: F401

STHLM = ZoneInfo("Europe/Stockholm")
ROLLER_RATT = ("SYSADMIN", "ADMIN", "BESLUTSFATTARE")
PERSONER = {"A": "Anna Andersson", "B": "Bertil Berg", "C": "Cecilia Carlsson", "D": "David Dahl", "E": "Eva Ek", "F": "Filip Fors"}
RITA, ROLF, BO = "Rita Registrator", "Rolf Registrator", "Bo Beslutsfattare"
TITEL = {"DELEGATION": "Delegationsbeslut", "ATERKALLELSE": "Beslut om återkallelse av delegation"}


class Klocka:
    """Flyttar diariets klocka (stockholm_now) så att scenariot sträcker sig över flera år."""
    def __init__(self, monkeypatch):
        import sys
        self.nu = datetime(2027, 2, 1, 9, 0, tzinfo=STHLM)
        for namn, mod in list(sys.modules.items()):
            if namn.startswith("diarium") and hasattr(mod, "stockholm_now"):
                monkeypatch.setattr(mod, "stockholm_now", lambda: self.nu)

    def satt(self, ar, manad, dag):
        self.nu = datetime(ar, manad, dag, 9, 0, tzinfo=STHLM)


def _text(pdf):
    return [" ".join(p.get_text().split()) for p in fitz.open(stream=pdf)]


class Scen:
    def __init__(self, client, db, klocka):
        self.client, self.db, self.klocka = client, db, klocka
        self.rita, self.sam = _klient(client, "ADMIN"), _klient(client, "SYSADMIN")
        # Användare som skapas som admin i Inställningar.
        for nyckel, namn in PERSONER.items():
            assert _post(self.sam, "/api/anvandare", {"namn": namn, "roll": "BESLUTSFATTARE", "token": f"kod-{nyckel}-12345"}).status_code == 200
        assert _post(self.sam, "/api/anvandare", {"namn": ROLF, "roll": "ADMIN", "token": "kod-rolf-12345"}).status_code == 200
        self.rolf = self._in(ROLF, "kod-rolf-12345")
        c = self._q("SELECT id, namn, roll, aktiv, far_besluta FROM anvandare")
        self.id = {r[1]: r[0] for r in c}
        self.roll = {r[1]: r[2] for r in c}
        self.aktiv = {r[1] for r in c if r[3]}
        self.raw = {r[1] for r in c if r[4]}  # far_besluta = 1 i databasen (även för avstängda)
        self.rows = {r[0]: [r[1], r[2]] for r in self._q("SELECT id, typ, status FROM delegation")}
        self.pers, self.skapare, self.kod = {}, {}, {}
        self.reg = []  # (did, hid, aid, nr, ögonblicksbild)
        self.koder = {}  # kontrollkod -> (utkastets id, personer när koden gavs)
        assert self.raw == {BO} and list(self.rows.values()) == [["DELEGATION", "GALLER"]]

    # --- hjälpmedel ---
    def _q(self, sql, *a):
        c = sqlite3.connect(self.db)
        try:
            return c.execute(sql, a).fetchall()
        finally:
            c.close()

    def _in(self, namn, kod):
        from fastapi.testclient import TestClient
        c = TestClient(self.client.app)
        assert c.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False).status_code == 303
        return c

    def ids(self, *nycklar):
        return [self.id[PERSONER[n]] for n in nycklar]

    def effektiva(self):
        return {n for n in self.raw if n in self.aktiv and self.roll[n] in ROLLER_RATT}

    def sida(self):
        r = self.rita.get("/installningar")
        assert r.status_code == 200
        return BeautifulSoup(r.text, "html.parser").find(id="beslutsratt")

    def aterk_nr(self):
        """Ärendenumret för delegationsbeslutet som gäller nu."""
        r = self._q("SELECT a.arende_nr FROM delegation d JOIN handling h ON h.id = d.handling_id JOIN arende a ON a.id = h.arende_id "
                    "WHERE d.typ = 'DELEGATION' AND d.status = 'GALLER'")
        return r[0][0] if r else None

    # --- handlingar som användaren gör ---
    def grant_draft(self, nycklar, klient=None, extra=()):
        namn = [PERSONER[n] for n in nycklar]
        r = _utkast(klient or self.rita, [self.id[x] for x in namn] + list(extra))
        assert r.status_code == 200, r.text
        did = r.json()["id"]
        for i, (typ, st) in self.rows.items():  # ett nytt utkast ersätter det förra
            if typ == "DELEGATION" and st == "UTKAST":
                self.rows[i][1] = "BORTTAGET"
        self.rows[did] = ["DELEGATION", "UTKAST"]
        self.pers[did], self.skapare[did] = namn, RITA if klient is None else ROLF
        return did

    def avreg(self, nyckel_eller_namn, klient=None):
        namn = PERSONER.get(nyckel_eller_namn, nyckel_eller_namn)
        r = _avregistrera(klient or self.rita, self.id[namn])
        assert r.status_code == 200, r.text
        did = r.json()["id"]
        if did not in self.rows:
            self.rows[did] = ["ATERKALLELSE", "UTKAST"]
            self.pers[did], self.skapare[did] = [], RITA if klient is None else ROLF
        if namn not in self.pers[did]:
            self.pers[did] = sorted(self.pers[did] + [namn])
        return did

    def pdf(self, did, typ, klient=None):
        c = klient or self.rita
        url = f"/api/delegation/aterkallelse/{did}/pdf" if typ == "ATERKALLELSE" else f"/api/delegation/{did}/pdf"
        r = c.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf", (url, r.status_code)
        return r.content

    def kolla_pdf(self, pdf, did):
        """Rätt titel, namn och kontrollkod i brödtexten och i sidfoten på varje sida, och sidfoten överlappar inget."""
        typ = self.rows[did][0]
        kod = self._kod(did)
        sidor = _text(pdf)
        alla = " ".join(sidor)
        assert f"Kontrollkod: {kod}" in alla
        for namn in self.pers[did]:
            assert namn in alla, namn
        if typ == "ATERKALLELSE":
            nr = self.aterk_nr()
            assert (f"i ärende {nr}" in alla) == bool(nr)
            for gammal in (r[0] for r in self._q("SELECT a.arende_nr FROM delegation d JOIN handling h ON h.id = d.handling_id "
                                                 "JOIN arende a ON a.id = h.arende_id WHERE d.status != 'GALLER' AND d.typ = 'DELEGATION'")):
                assert f"i ärende {gammal}" not in alla, "hänvisar till ett beslut som inte längre gäller"
        for i, text in enumerate(sidor, 1):
            assert f"{TITEL[typ]} · Kontrollkod {kod} · Sida {i} av {len(sidor)}" in text, (i, text[-120:])
        for sida in fitz.open(stream=pdf):
            ord_ = sida.get_text("words")
            fot = [w for w in ord_ if w[1] > 790]
            kropp = [w for w in ord_ if w[1] <= 790]
            assert fot and kropp and max(w[3] for w in kropp) < min(w[1] for w in fot), "sidfoten får inte överlappa brödtexten"
            assert {round(w[1]) for w in fot} == {round(fot[0][1])}, "sidfoten är en rad"
        return sidor

    def _kod(self, did):
        from diarium import delegation
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        try:
            return delegation.kontrollkod(dict(c.execute("SELECT * FROM delegation WHERE id = ?", (did,)).fetchone()))
        finally:
            c.close()

    def registrera(self, did, klient=None, forvantat_ratt=None, nya_notiser=None):
        """Registrera det underskrivna beslutet och uppdatera modellen."""
        klient = klient or self.rita
        typ = self.rows[did][0]
        pdf = self.pdf(did, typ, klient)
        self.kolla_pdf(pdf, did)
        url = f"/api/delegation/aterkallelse/{did}/underskriven" if typ == "ATERKALLELSE" else f"/api/delegation/{did}/underskriven"
        assert klient.post(url, files={"file": ("u.pdf", pdf, "application/pdf")}, data={"bekraftar": "1"},
                           headers={"X-CSRF": klient.cookies.get("csrf"), "HX-Request": "true"}).status_code == 400, "osignerat"
        r = klient.post(url, files={"file": ("u.pdf", _signerad(pdf), "application/pdf")}, data={"bekraftar": "1"},
                        headers={"X-CSRF": klient.cookies.get("csrf"), "HX-Request": "true"})
        assert r.status_code == 200, r.text
        hid = r.json()["handling_id"]
        aid, nr = self._q("SELECT a.id, a.arende_nr FROM handling h JOIN arende a ON a.id = h.arende_id WHERE h.id = ?", hid)[0]
        assert nr.startswith(f"{self.klocka.nu.year}-"), nr
        # modellen
        utkastade = [i for i, (_, st) in self.rows.items() if st == "UTKAST" and i != did]
        if typ == "DELEGATION":
            for i, (t, st) in self.rows.items():
                if t == "DELEGATION" and st == "GALLER":
                    self.rows[i][1] = "UPPHORD"
            self.rows[did][1] = "GALLER"
            self.raw = {n for n in self.pers[did] if n in self.aktiv and self.roll[n] in ROLLER_RATT}
        else:
            self.rows[did][1] = "REGISTRERAD"
            self.raw -= set(self.pers[did])
        for i in utkastade:
            self.rows[i][1] = "BORTTAGET"
        self.avbrutna = utkastade
        self.reg.append((did, hid, aid, nr, self._ogonblick(hid, aid)))
        # loggen
        logg = self._q("SELECT efter FROM audit_logg WHERE tabell = 'delegation' AND rad_id = ? AND efter LIKE '%handling_id%'", str(did))
        assert len(logg) == 1 and json.loads(logg[0][0])["handling_id"] == hid
        for i in utkastade:
            rad = self._q("SELECT orsak, efter, aktor_id FROM audit_logg WHERE tabell = 'delegation' AND rad_id = ? AND orsak IS NOT NULL", str(i))
            assert [x[0] for x in rad] == [f"ersatt av beslut i ärende {nr}"], rad
            assert json.loads(rad[0][1])["status"] == "BORTTAGET"
            assert self._q("SELECT ersatt_i_arende FROM delegation WHERE id = ?", i)[0][0] == nr
        # notiser: alla aktiva utom den som registrerar får en, den som gjorde ett borttaget utkast får en till
        kl_namn = RITA if klient is self.rita else ROLF
        vantat = {self.id[n]: 1 for n in self.aktiv if n != kl_namn}
        for i in utkastade:
            if self.skapare[i] in self.aktiv:
                vantat[self.id[self.skapare[i]]] = vantat.get(self.id[self.skapare[i]], 0) + 1
        faktiskt = dict(self._q("SELECT anvandare_id, COUNT(*) FROM notis WHERE handling_id = ? GROUP BY anvandare_id", hid))
        assert faktiskt == vantat, (faktiskt, vantat)
        for i in utkastade:
            n = self._q("SELECT skal FROM notis WHERE handling_id = ? AND anvandare_id = ? AND skal LIKE 'Ditt utkast%'", hid, self.id[self.skapare[i]])
            assert len(n) == 1 and f"i ärende {nr}" in n[0][0] and "Gör ett nytt" in n[0][0]
        return hid, nr

    def _ogonblick(self, hid, aid):
        return (self._q("SELECT * FROM handling WHERE id = ?", hid), self._q("SELECT * FROM arende WHERE id = ?", aid),
                self._q("SELECT COUNT(*) FROM fil WHERE handling_id = ?", hid))

    # --- full kontroll ---
    def kolla(self, steg):
        db = self._q("SELECT id, typ, status FROM delegation ORDER BY id")
        assert db == [(i, t, s) for i, (t, s) in sorted(self.rows.items())], (steg, db)
        assert len([1 for t, s in self.rows.values() if t == "DELEGATION" and s == "GALLER"]) == 1
        assert self._q("SELECT COUNT(*) FROM delegation WHERE typ = 'DELEGATION' AND status = 'GALLER'")[0][0] == 1, steg
        assert self._q("SELECT COUNT(*) FROM delegation WHERE typ = 'DELEGATION' AND status = 'UTKAST'")[0][0] <= 1
        assert self._q("SELECT COUNT(*) FROM delegation WHERE typ = 'ATERKALLELSE' AND status = 'UTKAST'")[0][0] <= 1
        ratt = {r[0] for r in self._q("SELECT namn FROM anvandare WHERE far_besluta = 1 AND aktiv = 1 AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE')")}
        assert ratt == self.effektiva(), (steg, ratt, self.effektiva())
        assert {r[0] for r in self._q("SELECT namn FROM anvandare WHERE far_besluta = 1")} == self.raw, steg
        assert not self._q("SELECT 1 FROM anvandare WHERE far_besluta = 1 AND roll = 'REVISOR'"), "en revisor har aldrig rätten"
        # varje registrerat beslut har ett eget ärende och en handling, och de är orörda
        assert len({a for _, _, a, _, _ in self.reg}) == len(self.reg)
        for did, hid, aid, nr, bild in self.reg:
            assert self._ogonblick(hid, aid) == bild, f"{steg}: ärende {nr} har ändrats"
            assert self._q("SELECT handling_id FROM delegation WHERE id = ?", did)[0][0] == hid
            assert self._q("SELECT riktning, arende_id, avsandare FROM handling WHERE id = ?", hid) == [("UPPRATTAD", aid, "Styrelsen")]
            assert self._q("SELECT arende_nr FROM arende WHERE id = ?", aid)[0][0] == nr
        assert self._q("SELECT COUNT(*) FROM arende WHERE rubrik LIKE 'Delegationsbeslut%' OR rubrik LIKE 'Återkallelse%'"
                       )[0][0] == len(self.reg) + 1  # +1: demons eget beslut
        # sidan visar samma sak
        s = self.sida()
        assert {li.find("strong").get_text() for li in s.select("ul.med-ratt li")} == self.effektiva(), steg
        assert len(s.select('form[hx-post="/api/delegation/aterkallelse"]')) == len(self.effektiva() - set(self._pending_aterk())), steg
        utk = [i for i, (_, st) in self.rows.items() if st == "UTKAST"]
        for i in utk:
            typ = self.rows[i][0]
            pdf = self.pdf(i, typ)
            self.kolla_pdf(pdf, i)
            kod = self._kod(i)
            assert kod in s.get_text(), (steg, kod)
            assert s.find("a", href=(f"/api/delegation/aterkallelse/{i}/pdf" if typ == "ATERKALLELSE" else f"/api/delegation/{i}/pdf"))
            # kontrollkoden är unik för utkastet och ändras när personerna ändras
            tidigare = self.koder.get(kod)
            assert tidigare is None or tidigare == (i, tuple(self.pers[i])), f"{steg}: kontrollkoden {kod} används två gånger"
            self.koder[kod] = (i, tuple(self.pers[i]))
            assert self._q("SELECT utkast_sha FROM delegation WHERE id = ?", i)[0][0], "kontrollsumman för utkastet sparas"
            assert self.pdf(i, typ) == pdf, "PDF:en är densamma varje gång, annars matchar inte utskriften kontrollsumman"
        assert len(s.select("div.delegation-utkast")) == len(utk), steg

    def _pending_aterk(self):
        return [n for i, (t, st) in self.rows.items() if t == "ATERKALLELSE" and st == "UTKAST" for n in self.pers[i]]

    def notis_text(self):
        return " ".join(p.get_text(" ", strip=True) for p in self.sida().select("p.notis"))


def test_delegation_over_flera_ar(env, monkeypatch):
    client, db = env
    klocka = Klocka(monkeypatch)
    s = Scen(client, db, klocka)
    s.kolla("start")

    # a. Delegation till A, B, C (ersätter demons beslut: Bo förlorar rätten).
    d1 = s.grant_draft("ABC")
    s.kolla("a: utkast")
    assert s.effektiva() == {BO}
    _, nr_a = s.registrera(d1)
    s.kolla("a")
    assert s.effektiva() == {PERSONER[n] for n in "ABC"}
    assert s._q("SELECT id FROM delegation WHERE typ = 'DELEGATION' AND status = 'GALLER'") == [(d1,)]

    # b. Ett år senare: Avregistrera B. A och C behåller rätten.
    klocka.satt(2028, 3, 1)
    for fel in (BO, "Rut Revisor", RITA, PERSONER["D"]):  # ingen av dem har rätten
        antal = s._q("SELECT COUNT(*) FROM delegation")[0][0]
        assert _avregistrera(s.rita, s.id[fel]).status_code == 400
        assert s._q("SELECT COUNT(*) FROM delegation")[0][0] == antal
    assert _avregistrera(s.rita, 99999).status_code == 400
    d2 = s.avreg("B", klient=s.rolf)  # en annan registrator kan också
    s.kolla("b: utkast")
    assert s.effektiva() == {PERSONER[n] for n in "ABC"}, "rätten ligger kvar tills beslutet är registrerat"
    pdf_b = s.pdf(d2, "ATERKALLELSE")
    assert f"i ärende {nr_a}" in " ".join(_text(pdf_b)), "återkallelsen hänvisar till beslutet som gäller"
    s.registrera(d2, klient=s.rolf)
    s.kolla("b")
    assert s.effektiva() == {PERSONER["A"], PERSONER["C"]}

    # c. Ny delegation till A, C, D, E. Formuläret har redan A och C ikryssade. B kommer inte tillbaka.
    klocka.satt(2028, 9, 1)
    form = s.sida().find("form", attrs={"hx-post": "/api/delegation"})
    forkryssade = {s_["value"] for s_ in form.find_all("input", attrs={"name": "person_ids", "checked": True})}
    assert forkryssade == {str(x) for x in s.ids("A", "C")}, "de som får besluta nu är ikryssade"
    alla = {i["value"] for i in form.find_all("input", attrs={"name": "person_ids"})}
    assert {str(x) for x in s.ids("B", "D", "E", "F")} <= alla and str(s.id[RITA]) in alla
    assert "De som får besluta nu är redan ikryssade." in form.get_text() and "alla som ska få besluta måste vara ikryssade" in form.get_text()
    d3 = s.grant_draft("ACDE")
    s.kolla("c: utkast")
    _, nr_c = s.registrera(d3)
    s.kolla("c")
    assert s.effektiva() == {PERSONER[n] for n in "ACDE"} and PERSONER["B"] not in s.effektiva()
    assert s._q("SELECT status FROM delegation WHERE id = ?", d1) == [("UPPHORD",)]

    # d. Återkalla A och D i samma utkast. Avregistrera två gånger på samma person ändrar inget.
    klocka.satt(2029, 1, 15)
    d4 = s.avreg("A")
    kod_a = s._kod(d4)
    logg_fore = s._q("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'delegation'")[0][0]
    assert s.avreg("A") == d4 and s._kod(d4) == kod_a, "idempotent: samma person en gång till ändrar inget"
    assert s._q("SELECT COUNT(*) FROM audit_logg WHERE tabell = 'delegation'")[0][0] == logg_fore
    assert json.loads(s._q("SELECT personer FROM delegation WHERE id = ?", d4)[0][0])[0]["namn"] == PERSONER["A"]
    pdf_a = s.pdf(d4, "ATERKALLELSE")
    s.kolla("d: utkast med A")
    assert s.avreg("D") == d4
    assert s._kod(d4) != kod_a, "kontrollkoden ändras när personer läggs till"
    assert s._q("SELECT utkast_sha FROM delegation WHERE id = ?", d4)[0][0] is None, "ny PDF behövs"
    pdf_ad = s.pdf(d4, "ATERKALLELSE")
    assert pdf_ad != pdf_a and PERSONER["D"] in " ".join(_text(pdf_ad)) and PERSONER["D"] not in " ".join(_text(pdf_a))
    sidor_ad = s.kolla_pdf(pdf_ad, d4)
    assert f"i ärende {nr_c}" in " ".join(sidor_ad) and f"i ärende {nr_a}" not in " ".join(sidor_ad), "gäller beslutet från c, inte a"
    s.kolla("d: utkast")
    s.registrera(d4)
    s.kolla("d")
    assert s.effektiva() == {PERSONER["C"], PERSONER["E"]}

    # e. Utkast till återkallelse av C (av Rolf). Innan det är underskrivet registreras en ny delegation (C, E, F):
    #    återkallelsen är inaktuell och tas bort. C behåller rätten.
    klocka.satt(2029, 6, 1)
    d5 = s.avreg("C", klient=s.rolf)
    s.kolla("e: återkallelse väntar")
    assert s.effektiva() == {PERSONER["C"], PERSONER["E"]}
    pdf_gammal = s.pdf(d5, "ATERKALLELSE", s.rolf)
    d6 = s.grant_draft("CEF")
    s.kolla("e: båda utkasten väntar")
    assert s._kod(d5) != s._kod(d6), "olika utkast har olika kontrollkod"
    _, nr_e = s.registrera(d6)
    s.kolla("e")
    assert s.rows[d5] == ["ATERKALLELSE", "BORTTAGET"] and s.avbrutna == [d5]
    assert s.effektiva() == {PERSONER[n] for n in "CEF"}, "C behåller rätten"
    # Beskedet i Inställningar. Det gamla utkastet går inte att hämta eller registrera.
    notis = s.notis_text()
    assert f"Utkastet till beslut om återkallelse för {PERSONER['C']}" in notis, notis
    assert f"togs bort eftersom ett nytt beslut registrerades i ärende {nr_e}. Gör ett nytt om det behövs." in notis
    assert notis.count("togs bort") == 1, "bara återkallelsen togs bort"
    assert s.rita.get(f"/api/delegation/aterkallelse/{d5}/pdf").status_code == 404
    up = s.rolf.post(f"/api/delegation/aterkallelse/{d5}/underskriven", files={"file": ("u.pdf", _signerad(pdf_gammal), "application/pdf")},
                     data={"bekraftar": "1"}, headers={"X-CSRF": s.rolf.cookies.get("csrf")})
    assert up.status_code == 404, "den inaktuella återkallelsen kan inte registreras"
    assert s.effektiva() == {PERSONER[n] for n in "CEF"}
    assert s._q("SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal LIKE 'Ditt utkast till beslut om återkallelse%'", s.id[ROLF])[0][0] == 1
    # Beskedet försvinner med tiden ...
    klocka.satt(2029, 10, 1)
    assert "togs bort" not in s.notis_text()
    klocka.satt(2029, 6, 2)
    assert "togs bort" in s.notis_text()
    # ... och när ett nyare utkast av samma typ finns. Ett utkast av den andra typen påverkar inte beskedet.
    d7 = s.grant_draft("CEF")
    assert "togs bort" in s.notis_text()
    s.kolla("e: nytt utkast av andra typen")
    assert _post(s.rita, f"/api/delegation/{d7}/ta-bort").status_code == 200
    s.rows[d7][1] = "BORTTAGET"
    d8 = s.avreg("E")
    s.kolla("e: nytt utkast av samma typ")
    assert "togs bort" not in s.notis_text()
    assert _post(s.rita, f"/api/delegation/aterkallelse/{d8}/ta-bort").status_code == 200
    s.rows[d8][1] = "BORTTAGET"
    assert "togs bort" not in s.notis_text(), "ett borttaget utkast för hand ger inget besked"
    s.kolla("e: utkasten borttagna för hand")

    # f. Senare får B rätten igen (en tidigare återkallad person kan få den på nytt).
    klocka.satt(2030, 7, 1)
    form = s.sida().find("form", attrs={"hx-post": "/api/delegation"})
    assert {i["value"] for i in form.find_all("input", attrs={"name": "person_ids", "checked": True})} == {str(x) for x in s.ids("C", "E", "F")}
    d9 = s.grant_draft("BCEF")
    s.kolla("f: utkast")
    s.registrera(d9)
    s.kolla("f")
    assert s.effektiva() == {PERSONER[n] for n in "BCEF"}

    # g. E stängs av medan E ligger i ett utkast till återkallelse (E och B). Ett utkast till delegation väntar också.
    #    Avstängningen tar bort rätten direkt och E ur utkastet (kontrollkoden ändras). B ligger kvar i utkastet.
    klocka.satt(2030, 8, 1)
    d10 = s.avreg("E", klient=s.rolf)
    assert s.avreg("B", klient=s.rolf) == d10
    d11 = s.grant_draft("CF")
    kod10 = s._kod(d10)
    s.pdf(d10, "ATERKALLELSE")
    assert s._q("SELECT utkast_sha FROM delegation WHERE id = ?", d10)[0][0]
    assert _post(s.sam, f"/api/anvandare/{s.id[PERSONER['E']]}/inaktivera").status_code == 200
    s.aktiv.discard(PERSONER["E"])
    s.raw.discard(PERSONER["E"])  # avstängningen tar bort rätten direkt
    s.pers[d10] = [PERSONER["B"]]
    assert s._kod(d10) != kod10 and s._q("SELECT utkast_sha FROM delegation WHERE id = ?", d10)[0][0] is None
    s.kolla("g: E avstängd och borta ur utkastet, utkasten väntar")
    assert s.effektiva() == {PERSONER[n] for n in "BCF"}, "avstängda får inte besluta"
    s.registrera(d10, klient=s.rolf)
    s.kolla("g")
    assert s.avbrutna == [d11] and s.rows[d11] == ["DELEGATION", "BORTTAGET"], "återkallelsen tog bort utkastet till delegation"
    assert PERSONER["E"] not in s.raw and s.effektiva() == {PERSONER["C"], PERSONER["F"]}
    assert f"Utkastet till delegationsbeslut för {PERSONER['C']}, {PERSONER['F']}" in s.notis_text()
    assert _post(s.sam, f"/api/anvandare/{s.id[PERSONER['E']]}/aktivera").status_code == 200
    s.aktiv.add(PERSONER["E"])
    s.kolla("g: E aktiv igen")
    assert PERSONER["E"] not in s.effektiva(), "E får inte tillbaka rätten av sig själv"

    # h. F byter roll till revisor medan F ligger i ett utkast till delegation. F får inte rätten när beslutet registreras.
    klocka.satt(2031, 1, 10)
    d12 = s.grant_draft("CDF")
    assert _post(s.sam, f"/api/anvandare/{s.id[PERSONER['F']]}/roll", {"roll": "REVISOR"}).status_code == 200
    s.roll[PERSONER["F"]] = "REVISOR"
    s.raw.discard(PERSONER["F"])  # rollbytet tar bort rätten direkt
    s.kolla("h: F är revisor, utkastet väntar")
    assert s.effektiva() == {PERSONER["C"]}
    hid, _ = s.registrera(d12)
    s.kolla("h")
    assert s.effektiva() == {PERSONER["C"], PERSONER["D"]} and PERSONER["F"] not in s.effektiva()
    efter = json.loads(s._q("SELECT efter FROM audit_logg WHERE tabell = 'delegation' AND rad_id = ? AND efter LIKE '%handling_id%'", str(d12))[0][0])
    assert efter["fick_inte_ratt"] == [PERSONER["F"]] and PERSONER["F"] in efter["personer"]
    nytt = s._q("SELECT skal FROM notis WHERE handling_id = ? AND anvandare_id = ?", hid, s.id[ROLF])[0][0]
    assert PERSONER["F"] not in nytt and PERSONER["C"] in nytt and PERSONER["D"] in nytt, nytt
    assert _post(s.sam, f"/api/anvandare/{s.id[PERSONER['F']]}/roll", {"roll": "BESLUTSFATTARE"}).status_code == 200
    s.roll[PERSONER["F"]] = "BESLUTSFATTARE"
    s.kolla("h: F är beslutsfattare igen")
    assert PERSONER["F"] not in s.effektiva(), "rätten kommer inte tillbaka med rollen"

    # i. Ta bort ett utkast för hand och gör ett nytt.
    klocka.satt(2031, 2, 1)
    d13 = s.grant_draft("CDE")
    kod13 = s._kod(d13)
    s.kolla("i: utkast")
    assert _post(s.rita, f"/api/delegation/{d13}/ta-bort").status_code == 200
    s.rows[d13][1] = "BORTTAGET"
    s.kolla("i: utkast borttaget")
    assert _post(s.rita, f"/api/delegation/{d13}/ta-bort").status_code == 404
    assert s.rita.get(f"/api/delegation/{d13}/pdf").status_code == 404
    assert "togs bort" not in s.notis_text()
    assert s._q("SELECT ersatt_i_arende FROM delegation WHERE id = ?", d13) == [(None,)]
    d14 = s.grant_draft("CDEF")
    assert s._kod(d14) != kod13
    s.kolla("i: nytt utkast")
    # Registrera inte det borttagna utkastet.
    assert _ladda_upp(s.rita, d13, _signerad(s.pdf(d14, "DELEGATION"))).status_code == 404
    s.registrera(d14)
    s.kolla("i")
    assert s.effektiva() == {PERSONER[n] for n in "CDEF"}

    # Slutläge: sex gällande beslut i följd, åtta registrerade, och alla ärenden har sitt år.
    assert [r[3][:4] for r in s.reg] == ["2027", "2028", "2028", "2029", "2029", "2030", "2030", "2031", "2031"]
    assert len(s.reg) == 9
    assert s._q("SELECT COUNT(*) FROM delegation WHERE typ = 'DELEGATION' AND status = 'UPPHORD'") == [(6,)]  # demons beslut och fem av de sex nya


def test_avregistrera_pa_den_som_tappat_sin_roll_eller_blivit_avstangd(env):
    """Avregistrera nekas för den som saknar rätt, även en avstängd. Den som stängs av tas ur utkastet till återkallelse."""
    client, db = env
    rita, sam = _klient(client, "ADMIN"), _klient(client, "SYSADMIN")
    bo = _klient(client, "BESLUTSFATTARE")
    bo_id = sqlite3.connect(db).execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE'").fetchone()[0]
    did = _avregistrera(rita, bo_id).json()["id"]
    assert _post(sam, f"/api/anvandare/{bo_id}/inaktivera").status_code == 200
    assert bo.get("/beslut", follow_redirects=False).status_code == 303
    assert _avregistrera(rita, bo_id).status_code == 400, "avstängd: ingen rätt att återkalla"
    assert rita.get(f"/api/delegation/aterkallelse/{did}/pdf").status_code == 404, "utkastet blev tomt och är borttaget"
    c = sqlite3.connect(db)
    assert c.execute("SELECT far_besluta FROM anvandare WHERE id = ?", (bo_id,)).fetchone()[0] == 0
    assert c.execute("SELECT status FROM delegation WHERE id = ?", (did,)).fetchone()[0] == "BORTTAGET"
