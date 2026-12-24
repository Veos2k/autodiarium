"""Motorn i demon: en klocka som går att ställa, och en person som klickar i appen (docs/plan/2026-12-24_ny_demo.md, ND2).

Varje händelse körs på "sin" dag, i tidsordning, via sidornas egna rutter. Då blir frister, ärendenummer och logg rätt."""
import json
import os
import re
from time import perf_counter
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import time_machine

SE = ZoneInfo("Europe/Stockholm")
NU = datetime.now(SE).replace(microsecond=0)
KONTON = {"Rita": ("Rita Registrator", "ADMIN", "admin-token"), "Bo": ("Bo Beslutsfattare", "BESLUTSFATTARE", "beslutsfattare-token"),
          "Rut": ("Rut Revisor", "REVISOR", "revisor-token"), "Sam": ("Sam Systemadmin", "SYSADMIN", "sysadmin-token"),
          "Eva": ("Eva Elevhälsa", "EHT", "eht-token"), "Hugo": ("Hugo Huvudman", "HUVUDMAN", "huvudman-token"),
          "Lena": ("Lena Ledamot", "HUVUDMAN", "ledamot-token")}
DOD_AI = "http://127.0.0.1:9"  # historien byggs utan AI-stödet, utom där stegen kräver det
STEG = []


def arbetsdag(n):
    """Dagen n arbetsdagar före i dag."""
    from diarium.service import ar_arbetsdag
    d = NU.date()
    while n > 0:
        d -= timedelta(days=1)
        n -= ar_arbetsdag(d)
    return d


def steg(dagar, kl, ai=False):
    """Händelsen sker dagar arbetsdagar före i dag, klockan kl. ai: steget behöver det riktiga AI-stödet."""
    def spara(f):
        STEG.append((dagar, kl, len(STEG), ai, f))
        return f
    return spara


def kor(d, stanna=True):
    fel = []
    ordning = [(datetime.combine(arbetsdag(n), time.fromisoformat(kl), SE), i, ai, f) for n, kl, i, ai, f in STEG]
    for nar, _, ai, f in sorted(ordning, key=lambda x: x[:2]):
        nar = min(nar, NU)
        os.environ["LOCAL_LLM_URL"] = d.ai_url if ai else DOD_AI
        with time_machine.travel(nar, tick=True):
            d.c.cookies.clear()
            d.vem = d.c._porten = None
            borjan = perf_counter()
            try:
                f(d)
                if (s := perf_counter() - borjan) > 5:
                    print(f"  {nar:%m-%d} {f.__name__}: {s:.0f} s", flush=True)
            except Exception as e:
                if stanna:
                    raise
                fel.append(f"{nar:%m-%d %H:%M} {f.__name__}: {type(e).__name__}: {str(e)[:420]}")
    return fel


class Demo:
    def __init__(self, katalog):
        from fastapi.testclient import TestClient
        from diarium.api import app
        from diarium.db import connect
        from diarium.store import Store
        self.c, self.v, self.vem = TestClient(app), {}, None
        self.conn, self.store = connect(os.environ["DIARIUM_DB"]), Store(os.environ["DIARIUM_STORE"])
        # Under historien "finns" en e-postserver, så att mejl och länkar går i väg som på en riktig skola. Inget skickas.
        from diarium import epost
        epost.installd, epost.skicka = (lambda: True), (lambda *a, **k: None)
        self.ai_url = os.environ.get("DEMO_AI_URL", "http://127.0.0.1:8080")

    # --- personen vid datorn ---
    def som(self, vem):
        if self.vem != vem:
            self.c.cookies.clear()
            self.c._porten = None
            namn, _, kod = KONTON[vem]
            r = self.c.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
            assert r.status_code == 303, r.text[:200]
            self.vem = vem
        return self

    def personal(self, namn):
        """Personalingången: adressen bekräftas med länken i mejlet, som personen gör."""
        from skolan import adress
        self.c.cookies.clear()
        self.vem = None
        from anmal_hjalp import porten
        self.c._porten = None
        porten(self.c, adress(namn))
        return self

    def post(self, url, data=None, filer=None, ok=(200, 201, 204, 303)):
        r = self.c.post(url, data=data or {}, files=filer, headers={"X-CSRF": self.c.cookies.get("csrf", "")}, follow_redirects=False)
        assert r.status_code in ok, f"{url} {r.status_code} {re.sub(r'<[^>]+>', ' ', r.text)[:300]}"
        return r

    def get(self, url):
        r = self.c.get(url)
        assert r.status_code == 200, (url, r.status_code)
        return r

    # --- uppslag ---
    def rad(self, sql, *par):
        r = self.conn.execute(sql, par).fetchone()
        return r[0] if r else None

    def konto(self, vem):
        return dict(self.conn.execute("SELECT * FROM anvandare WHERE namn = ?", (KONTON[vem][0],)).fetchone())

    def person(self, namn, klass=None):
        return str(self.rad("SELECT id FROM person WHERE namn = ? AND (? IS NULL OR klass = ?) ORDER BY id", namn, klass, klass))

    def fil(self, hid):
        """Filen som maskas: den senaste PDF-kopian, annars originalet."""
        return self.rad("SELECT id FROM fil WHERE handling_id = ? AND mime = 'application/pdf' AND roll IN ('PDF', 'ORIGINAL', 'BILAGA') "
                        "ORDER BY roll = 'PDF' DESC, id DESC", hid)

    def arende(self, hid):
        return self.rad("SELECT arende_id FROM handling WHERE id = ?", hid)

    # --- elevärenden ---
    def uppgift(self, aid, mall, data):
        uid = self.rad("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = ? AND klar_at IS NULL ORDER BY id", aid, mall)
        assert uid, (aid, mall, [tuple(r) for r in self.conn.execute("SELECT mall, klar_at FROM arende_uppgift WHERE arende_id = ?", (aid,))])
        return self.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data)

    def med(self, aid, namn, roll=None, klass=None, **extra):
        r = self.post(f"/api/eht/arenden/{aid}/deltagare-person", {"person_id": self.person(namn, klass), **({"roll": roll} if roll else {}), **extra})
        return str(r.json()["id"])

    # --- det AI-stödet gör i historien ---
    def klassa(self, hid, h, nar):
        from diarium import service as s
        egen = h["sort"] == "EGEN"
        s.klassa(self.conn, hid, "inkommen_handling", "ALLMAN", h["proc"], "UPPRATTAD" if egen else "INKOMMEN", nar.isoformat(),
                 None if egen else h["fran"], None if egen else "Åsmyrans Friskola AB", h["beskr"], h["lagrum"], h["falt"],
                 "Innehållet kan omfattas av " + ", ".join(h["lagrum"]) + ". Markeringen är inget beslut." if h["lagrum"]
                 else "Inga känsliga uppgifter. Inget döljs i diariet.", aktor=("AI", None), larm=h["larm"],
                 upprattad_av=h["fran"] if egen else None, handlingstyp=h["typ"],
                 sakerhet={"niva": "ROD" if h["larm"] else "GRON", "skal": ["Larm: kontrollera." if h["larm"] else "Tydlig handling."]})
        assert self.rad("SELECT handlingstyp FROM handling WHERE id = ?", hid) == h["typ"], ("typen finns inte i planen", h["typ"])
        s.sekretess_forslag_spara(self.conn, hid, h["lagrum"], h["falt"], "Prövad när handlingen kom in.", aktor=("AI", None))
        s.tagg_satt(self.conn, hid, h["taggar"])


def datum(text, dag):
    """«n» i texten blir datumet n dagar från dag."""
    return re.sub(r"«(-?\d+)»", lambda m: (dag + timedelta(days=int(m.group(1)))).isoformat(), text)


def om(dagar):
    return (date.today() + timedelta(days=dagar)).isoformat()
