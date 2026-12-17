import atexit
import contextlib
import fcntl
import gc
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading

_DELAD_ROT = tempfile.mkdtemp(prefix=f"pytest-delad-rot-{os.getpid()}-")
atexit.register(shutil.rmtree, _DELAD_ROT, ignore_errors=True)

os.environ["DIARIUM_SCHEMA"] = "0"  # schemat i webbservern startar aldrig i testerna
os.environ["DIARIUM_DEMO_INLAMNING"] = _DELAD_ROT  # egen rot per testkörning så parallella pytest-körningar inte krockar
os.environ["DIARIUM_JOBB_SYNKRONT"] = "1"  # jobb som startas från webbsidan körs klart innan svaret (bara i testerna)

sys.path.insert(0, os.path.dirname(__file__))  # så att "import seed_demo" hittar samma fil som testerna importerar

import anyio
import bs4
import pytest
from starlette.testclient import TestClient as _StarletteTestClient

# Använd redan installerade lxml (C-baserad, ~1,8x snabbare) när tester anger "html.parser" (SP6).
# test_lagwiki_uppdatering.py jämför explicit med stdlib html.parser och återställs i fixturen nedan.
_orig_bs_init = bs4.BeautifulSoup.__init__


def _snabb_bs_init(self, markup="", features=None, *args, **kwargs):
    if features == "html.parser":
        features = "lxml"
    return _orig_bs_init(self, markup, features, *args, **kwargs)


bs4.BeautifulSoup.__init__ = _snabb_bs_init

# En delad asyncio-portal per xdist-worker så bare TestClient(app) inte startar/stänger en ny OS-tråd per HTTP-anrop (SP6).
_DELAD_PORTAL = None
_DELAD_PORTAL_TID = None
_orig_portal_factory = _StarletteTestClient._portal_factory


@contextlib.contextmanager
def _snabb_portal_factory(self):
    if self.portal is not None:
        yield self.portal
    elif (_DELAD_PORTAL is not None
          and threading.get_ident() != _DELAD_PORTAL_TID
          and self.async_backend == {"backend": "asyncio", "backend_options": {}}):
        yield _DELAD_PORTAL
    else:
        with _orig_portal_factory(self) as portal:
            yield portal


_StarletteTestClient._portal_factory = _snabb_portal_factory

# LPT-schemaläggning (SP6): starta de tyngsta testerna först så xdist-workers slipper eftersläntrare.
_TUNGA_FILER = {
    "test_delegation_scenario.py": 0,
    "test_klickbarhet.py": 1,
    "test_earkiv.py": 2,
    "test_backup_jobb.py": 3,
    "test_statistik_ladda_ner.py": 4,
    "test_godkannande.py": 5,
    "test_seed_dag.py": 6,
    "test_sok.py": 7,
    "test_backup_sida.py": 8,
    "test_styrelsen_utseende.py": 9,
    "test_utdrag.py": 10,
    "test_styrdokument_slim.py": 11,
}


def pytest_collection_modifyitems(items):
    items.sort(key=lambda it: _TUNGA_FILER.get(it.path.name, 100))


@pytest.fixture(scope="session", autouse=True)
def _test_optimeringar():
    """Aktiverar testspecifika hastighetsflaggor efter att pytest/coverage konfigurerats (aldrig i produktion; SP2/SP3/SP6)."""
    import jinja2 as _j2
    from diarium import db as _db_mod, konto as _konto, redact as _redact, ui as _ui
    _db_mod.FAST_TEST_DB = True         # PRAGMA journal_mode=MEMORY + synchronous=OFF + temp_store=MEMORY
    _konto.SCRYPT_N = 2**10             # test_konto.py verifierar produktionsvärdet SCRYPT_N_PRODUKTION = 2**15
    _redact.RASTER_DPI = 100            # test_harda_maskning_anonymisering.py verifierar RASTER_DPI_PRODUKTION = 200
    _ui.jinja_env.auto_reload = False   # mallar ändras inte under en testkörning
    bc_dir = os.path.join(tempfile.gettempdir(), f"diarium-jinja-bc-{os.getuid()}-{sys.version_info[0]}{sys.version_info[1]}")
    os.makedirs(bc_dir, exist_ok=True)
    _ui.jinja_env.bytecode_cache = _j2.FileSystemBytecodeCache(directory=bc_dir, pattern="__jinja2_%s.cache")
    gc.set_threshold(25000, 20, 20)     # färre GC-pauser i tunga BS4/Jinja-loopar med fortsatt begränsat minne
    yield


@pytest.fixture(scope="session", autouse=True)
def _delad_testclient_portal():
    global _DELAD_PORTAL, _DELAD_PORTAL_TID
    with anyio.from_thread.start_blocking_portal(backend="asyncio") as portal:
        _DELAD_PORTAL_TID = portal.call(threading.get_ident)
        _DELAD_PORTAL = portal
        try:
            yield
        finally:
            _DELAD_PORTAL = None
            _DELAD_PORTAL_TID = None


_TAKT_DICTS = (
    ("diarium.inlamning_rutter", ("_SENASTE",)),
    ("diarium.samtal", ("_SENASTE",)),
    ("diarium.ui", ("_BEGAR_SENASTE",)),
    ("diarium.eht", ("_ANMAL_SENASTE", "_GRANSKA_SENASTE", "_KOMPL_SENASTE", "_PERSONVAL_SENASTE")),
    ("diarium.foremal", ("_SENASTE", "_FORSLAG_SENASTE")),
    ("diarium.anteckning_portal", ("_SENASTE", "_FORSLAG_SENASTE")),
    ("diarium.klagomal_rutter", ("_KLAGOMAL_SENASTE", "_PERSONAL_KLAGOMAL_SENASTE")),
)


@pytest.fixture(autouse=True)
def _bs4_stdlib_for_lagwiki_test(request):
    for modnamn, attrs in _TAKT_DICTS:
        mod = sys.modules.get(modnamn)
        if mod is not None:
            for a in attrs:
                d = getattr(mod, a, None)
                if d:
                    d.clear()
    if request.path.name == "test_lagwiki_uppdatering.py":
        bs4.BeautifulSoup.__init__ = _orig_bs_init
        try:
            yield
        finally:
            bs4.BeautifulSoup.__init__ = _snabb_bs_init
    else:
        yield


@pytest.fixture(scope="session")
def seedmall(tmp_path_factory, worker_id):
    """En färdigseedad demodatabas, skapad exakt en gång över alla xdist-workers (SP2).

    Testerna kopierar mallen (seed_kopia) i stället för att köra seed() igen. Med fcntl.flock på
    xdist-rotkatalogen skapar bara den första workern mallen och övriga återanvänder den direkt
    med sin egen DIARIUM_DEMO_INLAMNING-rot så parallella inlämningstester inte krockar.
    """
    from seed_demo import seed
    if worker_id == "master":
        katalog = tmp_path_factory.mktemp("seedmall")
        seed(str(katalog))
        return str(katalog)
    rot = tmp_path_factory.getbasetemp().parent
    delad = rot / "seedmall_delad"
    klar = delad / ".ready"
    with open(rot / "seedmall.lock", "w") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        if not klar.exists():
            tmp_dir = rot / f"seedmall_bygg_{os.getpid()}"
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)
            tmp_dir.mkdir(parents=True, exist_ok=True)
            seed(str(tmp_dir))
            if delad.exists():
                shutil.rmtree(delad)
            tmp_dir.rename(delad)
            klar.write_text("ok")
        fcntl.flock(lockf, fcntl.LOCK_UN)
    lokal = tmp_path_factory.mktemp("seedmall_w")
    shutil.copy2(delad / "d.db", lokal / "d.db")
    os.symlink(delad / "obj", lokal / "obj")
    inlamning_rot = os.environ["DIARIUM_DEMO_INLAMNING"]
    mappar = []
    for under, beskr, kanal in [("skannat", "Scannade brev och avier till expeditionen", "SKANNER"),
                                ("mejl", "Sparade mejl och bilder som ska registreras", "UPPLADDNING")]:
        os.makedirs(os.path.join(inlamning_rot, under), exist_ok=True)
        mappar.append({"sokvag": os.path.join(inlamning_rot, under), "beskrivning": beskr,
                       "kanal": kanal, "tid": "", "behall": False, "aktiv": True})
    c = sqlite3.connect(lokal / "d.db")
    try:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar', ?)",
                  (json.dumps(mappar, ensure_ascii=False),))
        c.commit()
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        c.close()
    return str(lokal)


@pytest.fixture(autouse=True)
def _nollstall_inloggningssparr():
    """Spärren mot gissade koder finns i minnet. Varje test börjar utan tidigare fel."""
    from diarium.auth import SPARR, SPARR_KOD
    SPARR._fel.clear()
    SPARR_KOD._fel.clear()
    yield



@pytest.fixture(autouse=True)
def _ingen_riktig_sprakmodell_for_planen(monkeypatch):
    """Informationshanteringsplanen frågar språkmodellen i bakgrunden. I testerna svarar en påhittad modell direkt,
    så att ingen test väntar på eller belastar den riktiga. Tester som vill något annat byter själva ihp.LLM."""
    from diarium import ihp

    def fejk(system, prompt, schema):
        if "foljer_lagen" in schema.get("properties", {}):
            return {"foljer_lagen": True, "brister": [], "fragor": []}
        import json
        plan = json.loads(prompt.split("Planen:\n", 1)[1])
        return {"plan": plan, "andringar": "Inget ändrat.", "fragor": []}
    monkeypatch.setattr(ihp, "LLM", fejk)
    yield



@pytest.fixture(autouse=True)
def _ingen_riktig_lagtext(monkeypatch):
    """Lagwikins kontroll hämtar lagtext från riksdagen.se och EU. I testerna hämtas inget från nätet: texten är
    baslinjen (oförändrad) och språkmodellen är påhittad. Tester som vill något annat byter själva."""
    from diarium import lagkallor
    monkeypatch.setattr(lagkallor, "HAMTA", lambda url: next(
        (lagkallor.baslinje(k) or "" for k, v in lagkallor.KALLOR.items() if v["url"] == url), ""))
    monkeypatch.setattr(lagkallor, "FRAGA", lambda q: [])  # ingen konsoliderad version: grundakten
    monkeypatch.setattr(lagkallor, "LLM", lambda s, p: {"text": p.split("Sidan:\n", 1)[1].split("\n\nÄndrade paragrafer", 1)[0],
                                                         "sammanfattning": "Inget ändrat."})
    yield


@pytest.fixture(autouse=True)
def _ingen_libreoffice_i_testerna(monkeypatch):
    """PDF-kopian av ett kontorsdokument görs med LibreOffice i drift. I testerna skrivs texten ut i stället (snabbt).
    test_pdfkopia_libreoffice prövar LibreOffice på riktigt."""
    from diarium import pdfkopia
    if not hasattr(pdfkopia, "_kontor_riktig"):
        pdfkopia._kontor_riktig = pdfkopia._kontor_till_pdf
    monkeypatch.setattr(pdfkopia, "_kontor_till_pdf", lambda data, namn: None)


@pytest.fixture(autouse=True)
def _ingen_riktig_sekretesskontroll(monkeypatch):
    """AI-stödets kontroll av en människas sekretessändring (2026-10-08) anropar aldrig den riktiga modellen i testerna."""
    from diarium import agent

    async def fejk(handling_text, fore, efter, skal, sekretess_text, llm=None):
        return {"instammer": True, "kommentar": "Ändringen stämmer med sekretesskatalogen."}
    monkeypatch.setattr(agent, "granska_sekretessandring", fejk)


@pytest.fixture
def klagomal_ai(monkeypatch):
    """AI-stödet som kontrollerar klagomålets text innan huvudmannen ser den (klagomal.anonymisera, användaren
    2026-11-12): det svarar, och hittar inget mer att ta bort. Utan det väntar texten, och underlaget till styrelsen går
    inte att skapa. tests/test_klagomal_anonymt.py har sitt eget AI-stöd och prövar också när det inte svarar."""
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": []} if "strangar" in (schema or {}).get("properties", {}) else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    auto_godkann_tvatt(monkeypatch)


def auto_godkann_tvatt(monkeypatch):
    """Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 39): styrelsen ser den tvättade texten först när
    registratorn har godkänt den. Här godkänner registratorn direkt efter tvätten, så att testerna om klagomålets
    steg inte behöver göra det. Väntan och godkännandet över HTTP prövas i tests/test_tvatt_godkann.py."""
    from diarium import klagomal
    tvatta = klagomal.anonymisera

    async def anonymisera(conn, arende_id, llm=None):
        ok = await tvatta(conn, arende_id, llm)
        if ok:
            godkann_tvatt(conn, arende_id)
        return ok
    monkeypatch.setattr(klagomal, "anonymisera", anonymisera)


def _registrator(conn):
    return {"id": conn.execute("SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone()[0]}


def godkann_tvatt(conn, arende_id):
    """Registratorn godkänner klagomålets tvättade texter (klagomal.godkann_tvatt), som på ärendesidan."""
    from diarium import klagomal
    rader = klagomal.att_godkanna(conn, arende_id)
    if rader:
        klagomal.godkann_tvatt(conn, arende_id, _registrator(conn), klagomal.godkann_summa(rader))


def godkann_anonym(db, aid):
    """Ansvarig (eller rektorn när ingen aktiv behörig ansvarig finns) godkänner den anonyma kopian av ett
    elevärende (eht_anonym.godkann), som på sidan för kopian. Säkerhetsgranskningen pass 03, punkt 34."""
    from diarium import auth, eht_anonym
    from diarium.db import connect
    conn = connect(db) if isinstance(db, str) or hasattr(db, "__fspath__") else db
    try:
        a = conn.execute("SELECT anonym, tilldelad_id FROM arende WHERE id = ?", (aid,)).fetchone()
        ansvarig = conn.execute("SELECT id, roll FROM anvandare WHERE id = ? AND aktiv = 1",
                                (a["tilldelad_id"],)).fetchone() if a["tilldelad_id"] else None
        if ansvarig and set(auth.anvandarens_roller(conn, ansvarig["id"], ansvarig["roll"])) & {"BESLUTSFATTARE", "EHT"}:
            user = {"id": ansvarig["id"], "roll": ansvarig["roll"]}
        else:
            bo = conn.execute("SELECT id, roll FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()
            user = {"id": bo["id"], "roll": bo["roll"]}
        assert eht_anonym.godkann(conn, aid, user, eht_anonym.kopia_summa(a["anonym"]))
    finally:
        if conn is not db:
            conn.close()
