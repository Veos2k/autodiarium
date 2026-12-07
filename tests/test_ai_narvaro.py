"""Samlad AI-närvaro i Fråga AI (docs/plan/2026-12-02_ai_status_i_fraga_ai.md, A1–A8).

Testar:
- GET /api/ai/aktivitet för handling, begäran, EHT-uppgift, IHP, lagwiki, klagomål och huvudmansvar
- Strikt rollfiltrering (REVISOR, EHT, HUVUDMAN, ADMIN, BESLUTSFATTARE, oinloggad, /oppet)
- Inga personnamn i svaren
- HUVUDMAN får chattrutan i bara-status-läge (utan frågeformulär)
- X-Ai-Jobb på AI-startande POST-vägar
- app.js / app.css kontrakt (aiChatt, låst fält med meddelande, ingen pulserande .ai-yta-animation)
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401

STATIC = Path(__file__).resolve().parent.parent / "src" / "diarium" / "static"


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _db(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def _satt_puls(db):
    c = _db(db)
    with c:
        c.execute(
            "INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_puls', ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
        )
    c.close()


def test_aktivitet_kraver_inloggning_och_filtrerar_roller(env):
    """T3: Oinloggad får 401; REVISOR får tom jobblista; EHT och HUVUDMAN ser aldrig diariets jobb."""
    client, db = env
    assert client.get("/api/ai/aktivitet?bevaka=handling:1").status_code == 401

    _satt_puls(db)
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE gallrad_at IS NULL")
    bid = rader(db, "SELECT MIN(id) FROM begaran")

    # REVISOR får aldrig jobb från handling/begäran/EHT
    logga_in(client, "REVISOR")
    r = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid},begaran:{bid},lagwiki:1")
    assert r.status_code == 200
    data = r.json()
    assert data["jobb"] == [] and data["ko_steg"] == ""

    # EHT kommer åt vägen men får aldrig diariets handling/begäran/lagwiki
    logga_in(client, "EHT")
    r = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid},begaran:{bid},lagwiki:1")
    assert r.status_code == 200
    assert r.json()["jobb"] == []

    # HUVUDMAN kommer åt vägen men får aldrig diariets handling/begäran/lagwiki
    logga_in(client, "HUVUDMAN")
    r = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid},begaran:{bid},lagwiki:1")
    assert r.status_code == 200
    assert r.json()["jobb"] == []


def test_aktivitet_handling_och_begaran_hela_flodet(env):
    """T1 + T4: Skapa handling och begäran via HTTP -> aktivitet visar pagar -> klar med länk och utan personnamn."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")

    # Skapa en tjänsteanteckning via HTTP
    r = client.post(
        "/api/skapa/anteckning",
        data={"typ": "TELEFON", "rubrik": "Samtal om skolskjuts", "med_vem": "vårdnadshavare",
              "text": "Kort tjänsteanteckning om skolskjuts för bedömning.", "datum": "2026-03-02"},
        headers=_csrf(client),
    )
    assert r.status_code in (200, 201), r.text
    hid = rader(db, "SELECT MAX(id) FROM handling")

    # Handlingens sida har data-ai-jobb-kroken (inte en toppbanner med snurra)
    html = client.get(f"/handlingar/{hid}").text
    soup = BeautifulSoup(html, "html.parser")
    krok = soup.select_one("[data-ai-jobb]")
    assert krok is not None
    assert f"handling:{hid}" in krok["data-ai-jobb"]

    # Aktivitet: pågår steg 1
    res = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()
    assert res["ai_igang"] is True
    assert len(res["jobb"]) == 1
    j = res["jobb"][0]
    assert j["id"] == f"handling:{hid}" and j["status"] == "pagar" and j["tid"] == "lang"
    assert "annat" in j["text"].lower() or "under tiden" in j["text"].lower()
    assert j["url"] == f"/handlingar/{hid}"

    # Klar: process satt och ingen väntande sekretess
    c = _db(db)
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9', sekretess_ai_at = ? WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(timespec="seconds"), hid))
    c.close()
    res2 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()
    assert res2["jobb"][0]["status"] == "klar"

    # Skapa begäran via HTTP -> X-Ai-Jobb finns och aktivitet visar pagar -> klar
    rb = client.post(
        "/api/begaran",
        data={"text": "Protokollen från januari", "kanal": "BREV", "typ": "TF"},
        headers=_csrf(client),
    )
    assert rb.status_code in (200, 201), rb.text
    assert "X-Ai-Jobb" in rb.headers
    bid = rader(db, "SELECT MAX(id) FROM begaran")

    c = _db(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = NULL, ai_fel = NULL WHERE id = ?", (bid,))
    c.close()
    res_b = client.get(f"/api/ai/aktivitet?bevaka=begaran:{bid}").json()
    assert res_b["jobb"][0]["id"] == f"begaran:{bid}" and res_b["jobb"][0]["status"] == "pagar"

    c = _db(db)
    with c:
        c.execute("UPDATE begaran SET ai_forslag_at = ? WHERE id = ?",
                  (datetime.now(timezone.utc).isoformat(timespec="seconds"), bid))
    c.close()
    res_b2 = client.get(f"/api/ai/aktivitet?bevaka=begaran:{bid}").json()
    assert res_b2["jobb"][0]["status"] == "klar"
    assert res_b2["jobb"][0]["url"] == f"/begaran/{bid}"


def test_aktivitet_eht_uppgift_och_rollisolering(env):
    """EHT ser eget elevärendejobb men ADMIN får inte se EHT-jobb."""
    from diarium import eht_ai
    client, db = env
    logga_in(client, "EHT")
    r = client.post(
        "/api/arenden",
        data={"typ": "KRANKNING", "rubrik": "Händelse på skolgården"},
        headers=_csrf(client),
    )
    assert r.status_code in (200, 201), r.text
    aid = rader(db, "SELECT MAX(id) FROM arende")
    uid = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid} ORDER BY id LIMIT 1")

    eht_ai.PAGAR.add(uid)
    try:
        res = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()
        assert len(res["jobb"]) == 1
        assert res["jobb"][0]["status"] == "pagar"
        assert res["jobb"][0]["url"] == f"/eht/arenden/{aid}/uppgifter/{uid}"

        # ADMIN får inte se EHT-uppgiftsjobb
        logga_in(client, "ADMIN")
        assert client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()["jobb"] == []
    finally:
        eht_ai.PAGAR.discard(uid)

    logga_in(client, "EHT")
    res2 = client.get(f"/api/ai/aktivitet?bevaka=eht-u:{aid}:{uid}").json()
    assert res2["jobb"][0]["status"] == "klar"


def test_huvudman_far_chatt_i_bara_status_lage(env):
    """Beslut 2026-12-02: HUVUDMAN har #chatt nere till höger i bara-status-läge utan fritt frågeformulär."""
    client, _db_path = env
    logga_in(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman").text, "html.parser")
    chatt = s.select_one("details#chatt[data-bara-status='1']")
    assert chatt is not None, "HUVUDMAN ska ha #chatt i bara-status-läge"
    assert chatt.select_one("#chatt-logg") is not None
    assert chatt.select_one("#chatt-form") is None, "HUVUDMAN får inte ha frågeformuläret"
    assert chatt.select_one("#chatt-sidhjalp") is None
    # HUVUDMAN får fortfarande 403 på /api/chat
    r = client.post("/api/chat", data={"fraga": "Hej"}, headers=_csrf(client))
    assert r.status_code == 403


def test_publik_sida_har_aldrig_ai_chatt(env):
    """T3: Publika /oppet och /inlogg visar aldrig interna AI-chatten."""
    client, _db_path = env
    for url in ("/inlogg", "/hjalp"):
        s = BeautifulSoup(client.get(url).text, "html.parser")
        assert s.select_one("details#chatt") is None, url


def test_js_och_css_kontrakt_for_enhetlig_ai_narvaro():
    """Inga pulserande gradient-overlays kvar; aiChatt berättar om låst fält och bevakar jobb över sidor."""
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "diarium-chatt-jobb-" in js
    assert "/api/ai/aktivitet" in js
    assert "X-Ai-Jobb" in js
    assert "låser" in js.lower() or "låst" in js.lower()
    assert "@keyframes ai-drift" not in css and "@keyframes ai-andas" not in css
    assert ".chatt-aktiv-prick" in css and ".chatt-status" in css
    # Enhetlig, tema-anpassad Aurora Glass Hairline tänk-indikator utan steps(1)-hopp (beslut av användaren 2026-12-03)
    assert "@keyframes aiAurora" in css and "@keyframes aiFlare" in css and "translateX(" in css
    assert ".ai-aurora-wrap" in css and "var(--primary)" in css and "var(--accent)" in css
    assert "@keyframes chatt-sida" not in css and "steps(1)" not in css
    assert "uppdateraStatusNod" in js and "statusLika" in js and "byggAuroraVisir" in js


def test_aktivitet_ihp_lagwiki_och_huvudman_jav_samt_inga_personnamn(env):
    """T3 + A6: IHP och lagwiki bara för ADMIN; HUVUDMAN ser eget klagomål men inte vid jäv; inga personnamn i JSON."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")
    from diarium import ihp
    c = _db(db)
    ihp.forbered(c)
    u = ihp.utkast(c)
    with c:
        cur = c.execute(
            "INSERT INTO ihp_ai (version_id, typ, status, fraga, plan_hash, skapad_at) VALUES (?, 'GRANSKA', 'KOR', '', 'h', '2026-12-02T10:00:00+01:00')",
            (u["id"],),
        )
        jid = cur.lastrowid
    c.close()

    # ADMIN ser IHP-jobbet och lagwiki
    r = client.get(f"/api/ai/aktivitet?bevaka=ihp:{jid},lagwiki:1").json()
    ids = {j["id"]: j["status"] for j in r["jobb"]}
    assert ids[f"ihp:{jid}"] == "pagar" and ids["lagwiki:1"] == "klar"

    # BESLUTSFATTARE ser inte IHP/lagwiki
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/api/ai/aktivitet?bevaka=ihp:{jid},lagwiki:1").json()["jobb"] == []

    # HUVUDMAN skapar klagomål via HTTP -> ser klagomal:{aid} utan personnamn, men INTE efter själv-jäv
    logga_in(client, "HUVUDMAN")
    rk = client.post(
        "/api/klagomal",
        data={"rubrik": "Klagomål på undervisning", "omrade": "STOD", "kanal": "E-post", "vad": "Rektor Anna Andersson svarade sent."},
        headers=_csrf(client),
    )
    assert rk.status_code in (200, 201), rk.text
    aid = rader(db, "SELECT MAX(id) FROM arende")
    res_k = client.get(f"/api/ai/aktivitet?bevaka=klagomal:{aid}").json()
    assert len(res_k["jobb"]) == 1 and res_k["jobb"][0]["id"] == f"klagomal:{aid}"
    assert "Anna Andersson" not in json.dumps(res_k)

    # Efter själv-jäv ska klagomålet inte längre synas i /api/ai/aktivitet
    rj = client.post(f"/api/klagomal/{aid}/sjalv-jav", data={"bekrafta": "1"}, headers=_csrf(client))
    assert rj.status_code in (200, 204), rj.text
    assert client.get(f"/api/ai/aktivitet?bevaka=klagomal:{aid}").json()["jobb"] == []


def test_ai_sok_skickar_x_ai_jobb_med_tyst_kvitto(env):
    """A8: Ren AI-start-väg skickar X-Ai-Jobb med tyst_kvitto=true så ingen dubbel toppnotis visas."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")
    bid = rader(db, "SELECT MIN(id) FROM begaran WHERE status = 'NY'")
    r = client.post(f"/api/begaran/{bid}/ai-sok", headers=_csrf(client))
    assert r.status_code == 200, r.text
    assert "X-Ai-Jobb" in r.headers
    jobb = json.loads(r.headers["X-Ai-Jobb"])
    assert jobb[0]["id"] == f"begaran:{bid}" and jobb[0].get("tyst_kvitto") is True


def test_prova_om_handling_ger_aldrig_omladdningsloop(env):
    """Regressionstest (hittat live på /handlingar/17 2026-12-03): när en redan prövad handling
    (sekretess_ai_at satt) prövas om via /sekretess-forslag måste sidan och /api/ai/aktivitet
    vara helt överens genom steg 1 -> steg 2 -> klar (aldrig 'pagar' på sidan och 'klar' i API:t),
    och app.js måste ha spärr mot snabba upprepade auto-omladdningar."""
    client, db = env
    _satt_puls(db)
    logga_in(client, "ADMIN")

    # Hitta en ogranskad handling med extraherad text och simulera att den redan prövats en gång tidigare.
    c = _db(db)
    hid = c.execute(
        "SELECT h.id FROM handling h JOIN fil f ON f.handling_id = h.id "
        "WHERE h.granskad_av IS NULL AND h.gallrad_at IS NULL AND COALESCE(f.extraherad_text, '') != '' "
        "ORDER BY h.id LIMIT 1"
    ).fetchone()[0]
    with c:
        c.execute(
            "UPDATE handling SET process_kod = '9.9', sekretess_ai_at = '2026-12-02T10:00:00+01:00', "
            "sekretess_ai_begard_at = NULL WHERE id = ?",
            (hid,),
        )
    c.close()

    # Användaren klickar "Pröva om (klassa och pröva sekretess)" via HTTP (T1).
    r = client.post(f"/api/handlingar/{hid}/sekretess-forslag", headers=_csrf(client))
    assert r.status_code == 204, r.text

    # Steg 1 (process_kod IS NULL, sekretess_ai_begard_at satt, gammal sekretess_ai_at kvar):
    # Sidan får bara ha EN krok för handling:{hid} (steg 1, inte krockande steg 2), och API:t säger pagar steg 1.
    s1 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar1 = [json.loads(el["data-ai-jobb"]) for el in s1.select("[data-ai-jobb]")]
    flat1 = [j for sub in krokar1 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert len(flat1) == 1 and flat1[0]["status"] == "pagar" and flat1[0].get("steg") == 1, flat1
    api1 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api1["status"] == "pagar" and api1.get("steg") == 1, api1

    # Steg 2 (agenten har satt process_kod men sekretessprövningen pågår fortfarande med sekretess_ai_begard_at satt
    # och gamla sekretess_ai_at fortfarande icke-NULL): BÅDE sidan och API:t måste säga pagar steg 2!
    c = _db(db)
    with c:
        c.execute("UPDATE handling SET process_kod = '9.9' WHERE id = ?", (hid,))
    c.close()
    s2 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar2 = [json.loads(el["data-ai-jobb"]) for el in s2.select("[data-ai-jobb]")]
    flat2 = [j for sub in krokar2 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert len(flat2) == 1 and flat2[0]["status"] == "pagar" and flat2[0].get("steg") == 2, flat2
    api2 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api2["status"] == "pagar" and api2.get("steg") == 2, f"omladdningsloop! sidan=pagar men API={api2}"

    # Klar (agenten rensar sekretess_ai_begard_at och sätter ny sekretess_ai_at):
    # Sidan har noll krokar för handling:{hid} och API:t säger klar.
    c = _db(db)
    with c:
        c.execute(
            "UPDATE handling SET sekretess_ai_begard_at = NULL, sekretess_ai_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), hid),
        )
    c.close()
    s3 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar3 = [json.loads(el["data-ai-jobb"]) for el in s3.select("[data-ai-jobb]")]
    flat3 = [j for sub in krokar3 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert flat3 == [], flat3
    api3 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api3["status"] == "klar", api3

    # Redan godkänd handling som prövas om: sidan (sekr_jobb) och API:t är överens (pagar steg 2).
    c = _db(db)
    with c:
        c.execute(
            "UPDATE handling SET granskad_av = '1', granskad_at = '2026-12-02T11:00:00+01:00', "
            "sekretess_ai_begard_at = '2026-12-03T12:00:00+01:00' WHERE id = ?",
            (hid,),
        )
    c.close()
    s4 = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    krokar4 = [json.loads(el["data-ai-jobb"]) for el in s4.select("[data-ai-jobb]")]
    flat4 = [j for sub in krokar4 for j in (sub if isinstance(sub, list) else [sub]) if j.get("id") == f"handling:{hid}"]
    assert len(flat4) == 1 and flat4[0]["status"] == "pagar" and flat4[0].get("steg") == 2, flat4
    api4 = client.get(f"/api/ai/aktivitet?bevaka=handling:{hid}").json()["jobb"][0]
    assert api4["status"] == "pagar" and api4.get("steg") == 2, api4

    # Klientens skydd mot omladdningsloop finns i app.js.
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "farLaddaOm" in js


def test_a9_chatt_oppen_under_arbete_stang_efter_svar_las_och_sidbyten():
    """A9 (beslut av användaren 2026-12-07): kör den riktiga #chatt-IIFE:n i Node med virtuell klocka och sidbyten.
    Verifierar att Fråga AI hålls öppen under hela arbetet, bara stänger en viss tid efter svaret (utan blink),
    fortsätter vara öppen om nytt jobb startar före stängning, förblir öppen om den var öppen före arbetet eller låst,
    och för över allt tillstånd vid sidbyten och omladdningar."""
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node krävs för att testa app.js"
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    start = js.index("// Hjälpchatten. Samtalet finns bara i webbläsaren")
    iife_start = js.index("(() => {", start)
    # Hitta matchande slutet på #chatt-IIFE:n ("window.diariumAiChatt" ligger inuti den).
    efter_mark = js.index("document.getElementById('chatt-sidhjalp')", iife_start)
    iife_end = js.index("\n})();", efter_mark) + len("\n})();")
    chatt_iife = js[iife_start:iife_end]

    harness = r"""
const assert = (ok, msg) => { if (!ok) throw new Error('ASSERT FAIL: ' + msg); };

// Gemensamt webbläsarminne över sidbyten
const skapaLager = () => {
  const m = Object.create(null);
  return new Proxy({
    getItem(k) { return Object.prototype.hasOwnProperty.call(m, k) ? m[k] : null; },
    setItem(k, v) { m[k] = String(v); },
    removeItem(k) { delete m[k]; },
    clear() { for (const k of Object.keys(m)) delete m[k]; },
  }, {
    ownKeys() { return Object.keys(m); },
    getOwnPropertyDescriptor(t, k) {
      if (Object.prototype.hasOwnProperty.call(m, k)) return { enumerable: true, configurable: true, value: m[k] };
      return Object.getOwnPropertyDescriptor(t, k);
    },
  });
};

const ls = skapaLager();
const ss = skapaLager();
let nu = 1000000;
let nastaId = 1;
const timers = new Map();
let pollSvar = { jobb: [] };
let laddadeOm = 0;

global.localStorage = ls;
global.sessionStorage = ss;
Date.now = () => nu;
global.setTimeout = (fn, ms = 0) => {
  const id = nastaId++;
  timers.set(id, { fn, at: nu + Math.max(0, ms), interval: 0 });
  return id;
};
global.clearTimeout = id => { timers.delete(id); };
global.setInterval = (fn, ms = 0) => {
  const id = nastaId++;
  const step = Math.max(1, ms);
  timers.set(id, { fn, at: nu + step, interval: step });
  return id;
};
global.clearInterval = id => { timers.delete(id); };
global.requestAnimationFrame = fn => global.setTimeout(fn, 16);
global.cancelAnimationFrame = id => global.clearTimeout(id);
global.fetch = async (url) => {
  if (String(url).startsWith('/api/ai/aktivitet')) {
    return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(pollSvar)) };
  }
  return { ok: true, status: 204, json: async () => ({}), text: async () => '' };
};
global.vik = (d, oppen) => { d.open = oppen; };
global.rulla = () => {};
global.komponerar = () => false;

const spola = async (ms) => {
  const mal = nu + ms;
  for (let guard = 0; guard < 2000; guard++) {
    let tidigast = null;
    for (const [id, t] of timers.entries()) {
      if (t.at <= mal && (!tidigast || t.at < tidigast.t.at)) tidigast = { id, t };
    }
    if (!tidigast) break;
    nu = tidigast.t.at;
    const { id, t } = tidigast;
    if (t.interval) t.at = nu + t.interval;
    else timers.delete(id);
    t.fn();
    await Promise.resolve();
    await Promise.resolve();
  }
  nu = mal;
};

const flushMicro = async () => {
  for (let i = 0; i < 6; i++) await Promise.resolve();
};

const skapaNod = (tag = 'div', id = '') => {
  const klass = new Set();
  const attrs = Object.create(null);
  const lyss = Object.create(null);
  const el = {
    tagName: tag.toUpperCase(),
    id,
    dataset: Object.create(null),
    style: Object.create(null),
    children: [],
    parentNode: null,
    hidden: false,
    textContent: '',
    innerHTML: '',
    title: '',
    value: '',
    scrollTop: 0,
    scrollHeight: 100,
    clientHeight: 100,
    get className() { return [...klass].join(' '); },
    set className(v) { klass.clear(); String(v || '').split(/\s+/).filter(Boolean).forEach(c => klass.add(c)); },
    classList: {
      add: (...cs) => cs.forEach(c => klass.add(c)),
      remove: (...cs) => cs.forEach(c => klass.delete(c)),
      toggle: (c, f) => { if (f === undefined) { if (klass.has(c)) klass.delete(c); else klass.add(c); } else if (f) klass.add(c); else klass.delete(c); },
      contains: c => klass.has(c),
    },
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
    removeAttribute(k) { delete attrs[k]; },
    addEventListener(ev, fn) { (lyss[ev] = lyss[ev] || []).push(fn); },
    dispatch(ev, evt = {}) {
      evt.target = evt.target || el;
      evt.preventDefault = evt.preventDefault || (() => { evt.defaultPrevented = true; });
      for (const fn of (lyss[ev] || []).slice()) fn(evt);
    },
    append(...xs) {
      for (const x of xs) {
        if (x && typeof x === 'object') { x.parentNode = el; el.children.push(x); }
      }
    },
    prepend(x) { if (x && typeof x === 'object') { x.parentNode = el; el.children.unshift(x); } },
    after(x) {
      if (!el.parentNode || !x || typeof x !== 'object') return;
      const i = el.parentNode.children.indexOf(el);
      x.parentNode = el.parentNode;
      el.parentNode.children.splice(i + 1, 0, x);
    },
    insertBefore(x, ref) {
      if (!x || typeof x !== 'object') return;
      x.parentNode = el;
      const i = ref ? el.children.indexOf(ref) : -1;
      if (i >= 0) el.children.splice(i, 0, x); else el.children.push(x);
    },
    remove() {
      if (!el.parentNode) return;
      const i = el.parentNode.children.indexOf(el);
      if (i >= 0) el.parentNode.children.splice(i, 1);
      el.parentNode = null;
    },
    get firstElementChild() { return el.children[0] || null; },
    get lastElementChild() { return el.children[el.children.length - 1] || null; },
    get nextElementSibling() {
      if (!el.parentNode) return null;
      const i = el.parentNode.children.indexOf(el);
      return i >= 0 ? (el.parentNode.children[i + 1] || null) : null;
    },
    get previousElementSibling() {
      if (!el.parentNode) return null;
      const i = el.parentNode.children.indexOf(el);
      return i > 0 ? el.parentNode.children[i - 1] : null;
    },
    getBoundingClientRect() { return { top: 0, height: 20 }; },
    contains(n) {
      let cur = n;
      while (cur) { if (cur === el) return true; cur = cur.parentNode; }
      return false;
    },
    closest(sel) {
      let cur = el;
      while (cur) {
        if (sel.split(',').some(s => {
          s = s.trim();
          if (s.startsWith('#')) return cur.id === s.slice(1);
          if (s.startsWith('.')) return cur.classList.contains(s.slice(1));
          return cur.tagName === s.toUpperCase();
        })) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(sel) {
      if (sel === ':scope > summary') return el.children.find(c => c.tagName === 'SUMMARY') || null;
      if (sel === '.chatt-aktiv-prick') return el._prick || null;
      if (sel === ':scope > p.chatt-status-text') return el.children.find(c => c.classList.contains('chatt-status-text')) || null;
      if (sel === ':scope > p.chatt-status-meta') return el.children.find(c => c.classList.contains('chatt-status-meta')) || null;
      if (sel === ':scope > .chatt-status-visir') return el.children.find(c => c.classList.contains('chatt-status-visir')) || null;
      if (sel === ':scope > p.chatt-status-atgard') return el.children.find(c => c.classList.contains('chatt-status-atgard')) || null;
      if (sel === 'button[type=submit]') return el._submit || null;
      return null;
    },
    querySelectorAll() { return []; },
  };
  return el;
};

let aktuellSida = null;
const laddaSida = (pathname = '/', opts = {}) => {
  timers.clear();
  const docLyss = Object.create(null);
  const winLyss = Object.create(null);
  const chattEl = skapaNod('details', 'chatt');
  chattEl.dataset.minns = 'chatt';
  let _open = !!opts.serverOpen;
  Object.defineProperty(chattEl, 'open', {
    get() { return _open; },
    set(v) {
      const ny = !!v;
      if (ny === _open) return;
      _open = ny;
      // Riktig HTML-<details> köar toggle-händelsen asynkront; data-minns-lyssnaren rensar tyst efter chatt-lyssnaren.
      const seq = _open;
      Promise.resolve().then(() => {
        if (_open === seq) chattEl.dispatch('toggle');
      });
    },
  });
  const summary = skapaNod('summary');
  const prick = skapaNod('i');
  prick.className = 'chatt-aktiv-prick';
  prick.hidden = true;
  chattEl._prick = prick;
  summary.append(prick);
  const logg = skapaNod('div', 'chatt-logg');
  const form = skapaNod('form', 'chatt-form');
  const fraga = skapaNod('textarea', 'chatt-fraga');
  form._submit = skapaNod('button');
  form.fraga = fraga;
  form.append(fraga);
  const lasKnapp = skapaNod('button', 'chatt-las');
  lasKnapp.setAttribute('aria-pressed', opts.serverLocked ? 'true' : 'false');
  chattEl.append(summary, lasKnapp, logg, form);

  const krokar = (opts.krokar || []).map(k => {
    const d = skapaNod('div');
    d.dataset.aiJobb = JSON.stringify(k);
    return d;
  });
  const body = skapaNod('body');
  body.dataset.inlogg = opts.inlogg || 'sess-1';
  const utanfor = skapaNod('button', 'utanfor');
  body.append(chattEl, utanfor);

  global.location = {
    pathname,
    search: '',
    hash: '',
    href: 'https://test.local' + pathname,
    reload() { laddadeOm++; },
    replace() { laddadeOm++; },
    assign() {},
  };
  global.window = {
    addEventListener(ev, fn) { (winLyss[ev] = winLyss[ev] || []).push(fn); },
    dispatch(ev, evt = {}) { for (const fn of (winLyss[ev] || []).slice()) fn(evt); },
    diariumAiChatt: null,
  };
  global.document = {
    body,
    hidden: false,
    cookie: 'csrf=tok123',
    addEventListener(ev, fn) { (docLyss[ev] = docLyss[ev] || []).push(fn); },
    dispatch(ev, evt = {}) { for (const fn of (docLyss[ev] || []).slice()) fn(evt); },
    getElementById(id) {
      return ({ chatt: chattEl, 'chatt-logg': logg, 'chatt-form': form, 'chatt-fraga': fraga, 'chatt-las': lasKnapp }[id]) || null;
    },
    querySelector(sel) { return null; },
    querySelectorAll(sel) { return sel === '[data-ai-jobb]' ? krokar : []; },
    createElement(tag) { return skapaNod(tag); },
    createTextNode(t) { return { textContent: String(t) }; },
    createDocumentFragment() { return skapaNod('frag'); },
  };

  // Kör den riktiga #chatt-IIFE:n
  __CHATT_IIFE__

  // Registrera data-minns-lyssnaren precis som längre ned i app.js
  chattEl.addEventListener('toggle', () => {
    if (chattEl.dataset.tyst) { delete chattEl.dataset.tyst; return; }
  });

  aktuellSida = {
    chattEl, lasKnapp, form, fraga, utanfor,
    anvandareToggle(nyOpen) {
      delete chattEl.dataset.tyst;
      chattEl.open = nyOpen;
    },
    klickaLas() { lasKnapp.dispatch('click'); },
    klickaUtanfor() { document.dispatch('pointerdown', { target: utanfor }); },
    skrivUtanfor() { document.dispatch('keydown', { target: utanfor }); },
    chatt: window.diariumAiChatt,
  };
  return aktuellSida;
};

(async () => {
  // 1. Öppen under hela arbetet (även 60 s och klick utanför), stänger först 8 s efter svar.
  let s = laddaSida('/handlingar/1');
  assert(!s.chattEl.open, '1a: stängd från start');
  s.chatt.starta({ id: 'doc:1', text: 'Analyserar dokument…' });
  await flushMicro();
  assert(s.chattEl.open, '1b: öppnas när arbetet startar');
  await spola(15000);
  assert(s.chattEl.open, '1c: ska INTE stängas medan den tänker efter 15 s');
  s.klickaUtanfor();
  s.skrivUtanfor();
  await flushMicro();
  assert(s.chattEl.open, '1d: klick/skrivning utanför ska INTE stänga under arbete');
  await spola(45000);
  assert(s.chattEl.open, '1e: fortfarande öppen efter 60 s arbete');
  s.chatt.klar('doc:1', 'Analysen är klar!');
  await flushMicro();
  assert(s.chattEl.open, '1f: fortfarande öppen direkt när svaret kom');
  s.klickaUtanfor();
  await flushMicro();
  assert(s.chattEl.open, '1g: blinkar INTE igen direkt vid klick utanför när svaret just kom');
  await spola(5000);
  assert(s.chattEl.open, '1h: fortfarande öppen 5 s efter svaret');
  await spola(4000);
  assert(!s.chattEl.open, '1i: stänger sig automatiskt efter visningstiden');

  // 2. Nytt jobb innan chatten hunnit stänga sig -> avbryter nedräkning och fortsätter vara öppen.
  s.chatt.starta({ id: 'doc:2', text: 'Jobb 2…' });
  await flushMicro();
  assert(s.chattEl.open, '2a: öppen under jobb 2');
  s.chatt.klar('doc:2', 'Jobb 2 klart');
  await spola(5000);
  assert(s.chattEl.open, '2b: öppen under nedräkning efter jobb 2');
  s.chatt.starta({ id: 'doc:3', text: 'Jobb 3…' });
  await flushMicro();
  await spola(25000);
  assert(s.chattEl.open, '2c: nedräkningen avbröts när jobb 3 startade — fortsatt öppen efter 25 s');
  s.chatt.klar('doc:3', 'Jobb 3 klart');
  await spola(5000);
  assert(s.chattEl.open, '2d: ny nedräkning efter jobb 3 (5 s)');
  await spola(4000);
  assert(!s.chattEl.open, '2e: stängs efter att jobb 3 blivit klart + visningstid');

  // 3. Redan öppen före arbetet -> förblir öppen även efter klart och över sidbyten.
  s.anvandareToggle(true);
  await flushMicro();
  assert(s.chattEl.open, '3a: användaren öppnade chatten');
  s.chatt.starta({ id: 'doc:4', text: 'Jobb 4…' });
  await spola(10000);
  s.chatt.klar('doc:4', 'Jobb 4 klart');
  await spola(20000);
  assert(s.chattEl.open, '3b: var öppen före arbetet -> förblir öppen efter 20 s');
  s = laddaSida('/sok');
  await flushMicro();
  await spola(20000);
  assert(s.chattEl.open, '3c: användaröppet tillstånd följer med till nästa sida');
  s.anvandareToggle(false);
  await flushMicro();
  assert(!s.chattEl.open, '3d: användaren stänger själv');

  // 4. Låst i öppet läge -> förblir alltid öppen och följer med över snabba sidbyten.
  s.klickaLas();
  await flushMicro();
  assert(s.chattEl.open && s.lasKnapp.getAttribute('aria-pressed') === 'true', '4a: låst öppnar chatten');
  s.chatt.starta({ id: 'doc:5', text: 'Jobb 5…' });
  s.chatt.klar('doc:5', 'Jobb 5 klart');
  await spola(20000);
  assert(s.chattEl.open, '4b: låst chatt stängs aldrig efter klart');
  s = laddaSida('/arenden/1', { serverLocked: false, serverOpen: false });
  await flushMicro();
  assert(s.chattEl.open && s.lasKnapp.getAttribute('aria-pressed') === 'true', '4c: låst läge förs över även vid snabbt sidbyte');
  await spola(20000);
  assert(s.chattEl.open, '4d: fortfarande låst öppen');
  s.klickaLas();
  await flushMicro();
  s.anvandareToggle(false);
  await flushMicro();
  assert(!s.chattEl.open, '4e: upplåst kan stängas');

  // 5. Sidbyte medan bakgrundsjobb analyserar dokument + klart på annan sida + återstående tid vid nytt sidbyte.
  s = laddaSida('/skapa');
  pollSvar = { jobb: [{ id: 'handling:42', status: 'pagar', text: 'Analyserar handling 42…', url: '/handlingar/42', lank_text: 'Handling 42' }] };
  s.chatt.bevaka(pollSvar.jobb, true);
  await flushMicro();
  assert(s.chattEl.open, '5a: öppnas vid bakgrundsanalys');
  s = laddaSida('/sok');
  await flushMicro();
  assert(s.chattEl.open, '5b: fortsatt öppen efter sidbyte under pågående analys');
  await spola(21000);  // jämn multipel av 3000 ms pollintervall så nästa poll faller exakt efter +3000 ms
  assert(s.chattEl.open, '5c: fortsatt öppen efter 21 s poll på ny sida');
  pollSvar = { jobb: [{ id: 'handling:42', status: 'klar', text: 'Handling 42 klar!', url: '/handlingar/42', lank_text: 'Handling 42' }] };
  await spola(3000);
  assert(s.chattEl.open, '5d: öppen direkt när handling 42 blev klar');
  await spola(3000);
  s = laddaSida('/arenden/2');
  await flushMicro();
  assert(s.chattEl.open, '5e: återstående visningstid (~5 s) följer med vid sidbyte');
  await spola(3000);
  assert(s.chattEl.open, '5f: fortfarande öppen efter 6 s totalt');
  await spola(3000);
  assert(!s.chattEl.open, '5g: stängs efter 9 s totalt på nya sidan');

  // 6. Mjuk omladdning på samma sida när dokumentet blir klart -> blinkar inte bort, stannar kvar i ~8 s.
  laddadeOm = 0;
  s = laddaSida('/handlingar/55');
  pollSvar = { jobb: [{ id: 'handling:55', status: 'pagar', text: 'Läser handling 55…', url: '/handlingar/55', lank_text: 'Handling 55' }] };
  s.chatt.bevaka(pollSvar.jobb, true);
  await flushMicro();
  assert(s.chattEl.open, '6a: öppen under analys på handlingssidan');
  pollSvar = { jobb: [{ id: 'handling:55', status: 'klar', text: 'Handling 55 klar!', url: '/handlingar/55', lank_text: 'Handling 55' }] };
  await spola(3000);
  assert(laddadeOm >= 1, '6b: triggade mjuk omladdning');
  await spola(100);
  s = laddaSida('/handlingar/55');
  await flushMicro();
  assert(s.chattEl.open, '6c: fortsatt öppen direkt efter omladdningen (inget blink!)');
  await spola(5000);
  assert(s.chattEl.open, '6d: öppen 5 s efter omladdning');
  await spola(4000);
  assert(!s.chattEl.open, '6e: stänger sig efter visningstiden');

  // 7. Användaren minimerar manuellt under pågående jobb -> stannar minimerad vid sidbyte, öppnas igen när svaret kommer.
  s = laddaSida('/skapa');
  pollSvar = { jobb: [{ id: 'handling:99', status: 'pagar', text: 'Läser 99…', url: '/handlingar/99', lank_text: 'Handling 99' }] };
  s.chatt.bevaka(pollSvar.jobb, true);
  await flushMicro();
  assert(s.chattEl.open, '7a: öppen vid start');
  s.anvandareToggle(false);
  await flushMicro();
  assert(!s.chattEl.open, '7b: användaren minimerade');
  s = laddaSida('/sok');
  await flushMicro();
  await spola(6000);
  assert(!s.chattEl.open, '7c: stannar minimerad efter sidbyte medan samma jobb pågår');
  pollSvar = { jobb: [{ id: 'handling:99', status: 'klar', text: 'Handling 99 klar!', url: '/handlingar/99', lank_text: 'Handling 99' }] };
  await spola(3000);
  assert(s.chattEl.open, '7d: öppnas när svaret kommer');
  await spola(5000);
  assert(s.chattEl.open, '7e: öppen 5 s efter svaret');
  await spola(4000);
  assert(!s.chattEl.open, '7f: stängs efter visningstiden');

  // 8. Hovring pausar nedräkningen och interaktion i chattformuläret gör den användaröppnad även över sidbyte.
  s = laddaSida('/skapa');
  s.chatt.starta({ id: 'doc:8', text: 'Jobb 8…' });
  await flushMicro();
  s.chatt.klar('doc:8', 'Jobb 8 klart');
  await spola(4000);
  s.chattEl.dispatch('pointerenter');
  await spola(20000);
  assert(s.chattEl.open, '8a: hovring pausar auto-stängning');
  s.chattEl.dispatch('pointerleave');
  await spola(5000);
  assert(s.chattEl.open, '8b: ny nedräkning efter pointerleave');
  s.chattEl.dispatch('focusin', { target: s.fraga });
  await spola(20000);
  assert(s.chattEl.open, '8c: fokus i chattfältet gör den användaröppnad (stängs inte automatiskt)');
  s = laddaSida('/sok');
  await flushMicro();
  await spola(20000);
  assert(s.chattEl.open, '8d: förblir användaröppnad över sidbyte');

  console.log('OK');
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
""".replace("__CHATT_IIFE__", chatt_iife)

    r = subprocess.run([node, "-e", harness], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0 and "OK" in r.stdout, f"STDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"



