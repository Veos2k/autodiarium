"""Gate (senior): mejl till diariets adress läses in direkt, med IMAP IDLE (användaren 2026-10-15).

Bara mejl som kommer efter att det slogs på läses in. Var vi är i brevlådan sparas efter varje mejl,
så att inget läses in två gånger efter en omstart. Lösenordet hamnar aldrig i läget som visas på sidan.
"""
import json
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

HEMLIGT = "abcd-efgh-ijkl-mnop"
MEJL = (b"From: Karin <karin@example.se>\r\nTo: diarium@skola.se\r\nSubject: Fakturan\r\n"
        b"Message-ID: <m%d@example.se>\r\nDate: Thu, 15 Oct 2026 20:00:00 +0200\r\n\r\nHej! Se fakturan.\r\n")


@pytest.fixture(autouse=True)
def _ren_miljo(monkeypatch):
    for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASS", "DIARIUM_SMTP_HOST", "DIARIUM_SMTP_USER", "DIARIUM_SMTP_PASS"):
        monkeypatch.delenv(k, raising=False)


class FalskImap:
    """En brevlåda i minnet med samma svar som imaplib ger."""

    def __init__(self, uids, uidnext):
        self.uids, self.uidnext, self.sett = list(uids), uidnext, []

    def response(self, namn):
        return "OK", [str(self.uidnext).encode()]

    def uid(self, kommando, *arg):
        if kommando == "search":
            fran = int(arg[1].split()[1].split(":")[0])
            traff = [u for u in self.uids if u >= fran] or self.uids[-1:]   # IMAP ger sista mejlet ändå
            return "OK", [" ".join(map(str, traff)).encode()]
        if kommando == "fetch":
            u = int(arg[0])
            return "OK", [(b'%d (UID %d INTERNALDATE "15-Oct-2026 20:00:01 +0200" BODY[] {99}' % (u, u), MEJL % u)]
        if kommando == "store":
            self.sett.append(int(arg[0]))
            return "OK", [b""]


def _spara(client, **falt):
    return client.post("/api/installningar/epost", data=falt, headers={"X-CSRF": client.cookies.get("csrf")})


def test_installningen_slar_pa_och_hittar_gmails_imapserver(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    from diarium import epost
    assert _spara(client, smtp_host="smtp.gmail.com", smtp_user="diarium@skola.se", smtp_pass=HEMLIGT,
                  imap_pa="0").status_code < 300
    assert epost.imap_konto() is None                                   # av
    assert _spara(client, imap_pa="1").status_code < 300
    assert epost.imap_konto() == ("imap.gmail.com", "diarium@skola.se", HEMLIGT)
    assert _spara(client, imap_host="imap.skola.se").status_code < 300
    assert epost.imap_konto()[0] == "imap.skola.se"
    sida = client.get("/installningar").text
    assert 'name="imap_pa"' in sida and HEMLIGT not in sida


def test_bara_nya_mejl_och_inget_tva_ganger(env, tmp_path):
    client, db = env
    from diarium import watch
    from diarium.store import Store
    conn = watch.connect(db)
    store = Store(str(tmp_path / "obj"))
    fore = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    brevlada = FalskImap([5, 6, 7], uidnext=8)
    senaste = watch._imap_start(conn, brevlada)
    assert senaste == 7                                                  # det gamla läses aldrig in
    assert watch._imap_hamta(conn, store, brevlada, senaste) == (7, 0)   # sista mejlet kommer tillbaka: hoppas över
    brevlada.uids += [8, 9]
    senaste, nya = watch._imap_hamta(conn, store, brevlada, senaste)
    assert (senaste, nya) == (9, 2) and brevlada.sett == [8, 9]
    assert conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore + 2
    # Efter en omstart börjar vi där vi slutade
    assert watch._imap_start(conn, FalskImap([5, 6, 7, 8, 9], uidnext=10)) == 9


def test_paslag_igen_borjar_om_fran_nu(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('imap_senaste_uid', '3')")
    _spara(client, smtp_host="smtp.gmail.com", smtp_user="d@skola.se", smtp_pass=HEMLIGT, imap_pa="0")
    _spara(client, imap_pa="1")
    assert c.execute("SELECT COUNT(*) FROM installning WHERE nyckel = 'imap_senaste_uid'").fetchone()[0] == 0


def test_idle_vantar_med_select_och_kan_lasa_efterat(monkeypatch):
    """IDLE väntar med select, inte med en tidsgräns på uttaget: efter en tidsgräns går uttaget inte att läsa
    (OSError: cannot read from timed out object, sett i demon 2026-10-15). Efter en minut läser vi ändå."""
    import select
    from diarium import watch

    class Idle:
        sock = object()

        def __init__(self, rader):
            self.rader, self.skickat = list(rader), []

        def _new_tag(self):
            return b"A1"

        def send(self, b):
            self.skickat.append(b)

        def readline(self):
            return self.rader.pop(0)

    vantat = []
    monkeypatch.setattr(select, "select", lambda r, w, x, t: (vantat.append(t) or r, [], []))
    i = Idle([b"+ idling\r\n", b"* 12 EXISTS\r\n", b"A1 OK IDLE terminated\r\n"])
    assert watch._idle(i) is True and i.skickat == [b"A1 IDLE\r\n", b"DONE\r\n"] and vantat == [60]
    monkeypatch.setattr(select, "select", lambda r, w, x, t: ([], [], []))
    i = Idle([b"+ idling\r\n", b"A1 OK\r\n"])
    assert watch._idle(i) is False and not i.rader


def test_idle_slutar_nar_servern_stanger_forbindelsen(monkeypatch):
    """Stängd förbindelse: readline ger b"" varje gång. Förut snurrade _idle då för alltid med en hel kärna
    (2026-11-05, diarium-watch på 100 % CPU i 21 timmar). Nu blir det IMAP4.abort, och imap_vakt kopplar upp igen."""
    import imaplib
    import select
    from diarium import watch

    class Stangd:
        sock = object()

        def _new_tag(self):
            return b"A1"

        def send(self, b):
            pass

        def readline(self):
            return b""

    monkeypatch.setattr(select, "select", lambda r, w, x, t: ([], [], []))
    with pytest.raises(imaplib.IMAP4.abort):
        watch._idle(Stangd())

    class StangdEfterDone(Stangd):
        rader = [b"+ idling\r\n"]

        def readline(self):
            return self.rader.pop(0) if self.rader else b""

    with pytest.raises(imaplib.IMAP4.abort):
        watch._idle(StangdEfterDone())


def test_laget_visar_aldrig_losenordet(env):
    client, db = env
    from diarium import watch
    conn = watch.connect(db)
    watch._imap_lage(conn, 3, "[AUTHENTICATIONFAILED] Invalid credentials", False)
    lage = json.loads(conn.execute("SELECT varde FROM installning WHERE nyckel = 'imap_lage'").fetchone()[0])
    assert lage["antal"] == 3 and lage["ansluten"] is False and HEMLIGT not in json.dumps(lage)


def test_diariets_egna_mejl_registreras_aldrig(env, tmp_path, monkeypatch):
    """Användaren 2026-11-02: diariets egna mejl (bekräftelsen, kvittot, frågan) är funktionsdokument och ska inte
    sparas alls. Förut registrerades de när en anmälare skrev diariets egen adress (UX-genomgången, handlingarna 70–72).
    De känns igen på rubriken som diariet sätter, eller på att avsändaren är diariets egen adress."""
    client, db = env
    from email.message import EmailMessage
    from diarium import epost, watch
    from diarium.store import Store
    monkeypatch.setenv("DIARIUM_SMTP_USER", "diarium@skola.se")
    eget = (b"From: Diarium [Kvitto] <diarium@skola.se>\r\nTo: diarium@skola.se\r\nSubject: Kvitto\r\n"
            b"Message-ID: <e%d@skola.se>\r\n\r\nKvitto.\r\n")
    # Ändrat medvetet (säkerhetsgranskningen pass 03, 2026-12-10): rubriken är en HMAC av Message-ID, inte "1", som
    # vem som helst kunde sätta. Ett mejl med "1" registreras nu; det prövas i test_sakerhet_pass03.py.
    rubrik = (b"From: Diarium <noreply@skola.se>\r\nX-Autodiarium-Utskick: %s\r\nSubject: Fraga\r\n"
              b"Message-ID: <r%%d@skola.se>\r\n\r\nFraga.\r\n") % epost.utskick_markering("<r2@skola.se>").encode()

    class Brevlada(FalskImap):
        def uid(self, kommando, *arg):
            if kommando == "fetch":
                u = int(arg[0])
                mejl = {1: eget, 2: rubrik}.get(u, MEJL)
                return "OK", [(b'%d (UID %d INTERNALDATE "15-Oct-2026 20:00:01 +0200" BODY[] {99}' % (u, u), mejl % u)]
            return super().uid(kommando, *arg)
    conn = watch.connect(db)
    fore = conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    b = Brevlada([1, 2, 3], uidnext=4)
    assert watch._imap_hamta(conn, Store(str(tmp_path / "obj")), b, 0) == (3, 1), "bara det tredje är ett riktigt mejl"
    assert conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore + 1 and b.sett == [1, 2, 3]
    # Det diariet skickar har rubriken.
    sant = []

    class Smtp:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def ehlo(self): pass
        def has_extn(self, x): return False
        def starttls(self, **k): pass
        def login(self, *a): pass
        def send_message(self, m): sant.append(m)
    import smtplib
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.skola.se")
    monkeypatch.setenv("DIARIUM_SMTP_PORT", "25")
    monkeypatch.delenv("DIARIUM_SMTP_USER")
    monkeypatch.setattr(smtplib, "SMTP", Smtp)
    epost.skicka("ola@skola.se", "Kvitto", "Hej")
    assert sant and epost.eget_utskick(sant[0])
    m = EmailMessage()
    m["From"] = "Karin <karin@example.se>"
    assert not epost.eget_utskick(m)
