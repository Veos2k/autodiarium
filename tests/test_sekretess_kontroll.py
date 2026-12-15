"""En människa som ändrar sekretessen skriver varför, och AI-stödet kontrollerar först (användaren 2026-10-08)."""
import re
import sqlite3

from bs4 import BeautifulSoup
from datetime import timedelta

import pytest

from diarium import service
from test_ui_flows import env, logga_in, rader, sekretess_kontroll  # noqa: F401


def _hid(db):
    return rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
                     "AND (sekretess_lagrum IS NULL OR sekretess_lagrum = '[]')")


def _hid_oppen(db):
    """En granskad handling utan sekretess som inte hör till ett elevärende: revisorn kommer åt den (auth.revisor_grind
    skickar elevärendena till /elevarenden)."""
    return rader(db, "SELECT MIN(h.id) FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                     "WHERE h.granskad_av IS NOT NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                     "AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]') "
                     "AND (a.id IS NULL OR a.typ NOT IN ('KRANKNING','ELEVHALSA','FRANVARO'))")


def _conn(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_kontrollen_galler_exakt_andringen_en_gang(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _hid(db)
    uid = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))
    c = _conn(db)
    with pytest.raises(ValueError, match="Skriv varför"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid))
    kid = service.sekretess_kontroll_skapa(c, hid, uid, ["OSL 23:1"], [], "Elevens hälsa.", {"instammer": False, "kommentar": "Tveksamt."})["id"]
    with pytest.raises(ValueError, match="annan ändring"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:2"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    with pytest.raises(ValueError, match="annan ändring"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", "999"), sekretess_kontroll_id=kid)
    # Människan bestämmer, också när AI-stödet har en invändning. Skälet och AI-stödets svar står i loggen.
    service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    orsak = rader(db, f"SELECT orsak FROM audit_logg WHERE tabell = 'handling' AND rad_id = '{hid}' ORDER BY id DESC LIMIT 1")
    assert "Elevens hälsa." in orsak and "invändning" in orsak and "Tveksamt." in orsak
    kid2 = service.sekretess_kontroll_skapa(c, hid, uid, [], [], "Fel handling.", {"instammer": None, "kommentar": ""})["id"]
    service.handling_andra(c, hid, {"sekretess_lagrum": []}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid2)
    with pytest.raises(ValueError, match="redan använd"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    kid = service.sekretess_kontroll_skapa(c, hid, uid, ["OSL 23:1"], [], "Igen.", {"instammer": True, "kommentar": ""})["id"]
    gammal = (service.stockholm_now() - timedelta(minutes=61)).isoformat()
    c.execute("UPDATE sekretess_kontroll SET skapad_at = ? WHERE id = ?", (gammal, kid)); c.commit()
    with pytest.raises(ValueError, match="äldre än en timme"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid), sekretess_kontroll_id=kid)
    # Andra ändringar och AI-stödet själv behöver ingen kontroll.
    service.handling_andra(c, hid, {"beskrivning": "Ny beskrivning"}, aktor=("ANVANDARE", uid))
    c.close()


def test_knappen_visar_ai_svaret_och_formularet_sparar(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _hid(db)
    sida = client.get(f"/handlingar/{hid}").text
    assert 'id="sekretess-kontroll-rad"' in sida and "Låt AI-stödet kontrollera" in sida
    r = client.post(f"/api/handlingar/{hid}/sekretess-kontroll", data={"skal": "x", "sekretess_lagrum": "OSL 23:1"},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 200 and "AI-stödet instämmer" in r.text and "<script" not in r.text
    r = client.post(f"/api/handlingar/{hid}/sekretess-kontroll", data={"skal": " "},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 400


def test_radens_text_forklarar_ordningen(env):
    client, db = env
    logga_in(client, "ADMIN")
    sida = client.get(f"/handlingar/{_hid(db)}").text
    assert "Först: låt AI-stödet kontrollera anledningen" in sida
    assert "Först den här. Därefter kan du spara." not in sida, "texten ovanför räcker (användaren 2026-10-20)"


def test_servermeddelandet_namner_knappen(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = _hid(db)
    uid = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))
    c = _conn(db)
    # Meddelandet nämner knappen som faktiskt syns då: "Spara ändringen" (användaren 2026-10-20).
    with pytest.raises(ValueError, match="Spara ändringen"):
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid))
    c.close()


def test_tom_anledning_visar_serverns_meddelande(env):
    """FL3 steg 12: tom anledning ska visa serverns "Skriv varför …" i stället för att ingenting händer."""
    client, db = env
    logga_in(client, "ADMIN")
    r = client.post(f"/api/handlingar/{_hid(db)}/sekretess-kontroll", data={"skal": " "},
                    headers={"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")})
    assert r.status_code == 400
    servertext = r.json()["detail"]
    assert servertext.startswith("Skriv varför")

    js = client.get("/static/app.js").text
    m = re.search(r"if \(!skal\.value\.trim\(\)\) \{(.*?)\}", js, re.S)
    assert m is not None, "kontrollen ska ha en egen väg för tom anledning"
    kropp = m.group(1)
    assert "meddela(" in kropp and "'fel'" in kropp, "meddelandet ska visas i app.js meddelanderuta"
    assert servertext in kropp, "samma ord som servern börjar med, inte en tyst retur"
    assert "skal.focus()" in kropp, "fokus ska stanna i fältet"

# --- Revisorn ser inte det som är dolt i diariet, inte heller i AI-stödets texter (fynd 2026-11-16) ---------------
def _handling_med_sekretessforslag(db, motivering):
    """AI:ts nattliga prövning på en granskad handling: den sparar motiveringen och föreslår en rättelse.
    Samma väg som i drift (service.sekretess_forslag_spara), ingen handskriven rad."""
    hid = _hid_oppen(db)
    c = _conn(db)
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], ["avsandare"], motivering, ("AI", None), modell="test")
    c.close()
    return hid


def test_revisorn_ser_inte_namn_i_ai_stodets_text(env):
    """Revisorn ser att AI-stödet har föreslagit en markering, inte motiveringen: den kan bära namn ur det som är
    dolt i diariet (fynd 2026-11-16). Registratorn ser den som förut."""
    client, db = env
    namn = "Karin Svensson"
    hid = _handling_med_sekretessforslag(db, f"Modern {namn} begär utredningen om sin dotter Elsa i 4B.")
    logga_in(client, "REVISOR")
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200, r.text[:300]
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert namn not in text and "Elsa" not in text, text[:600]
    # Hela AI-stödets ruta är borta för revisorn, inte bara skälet (användaren 2026-11-16).
    assert "AI-stödets säkerhet" not in text and "sakerhet-ruta" not in r.text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    text = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").select_one("main").get_text(" ")
    assert namn in text                                    # registratorn behöver skälet för att kunna pröva


def test_revisorn_ser_inte_ai_texten_i_ett_rattelseforslag(env):
    client, db = env
    namn = "Karin Svensson"
    hid = _handling_med_sekretessforslag(db, f"Modern {namn} begär ut sin dotters utredning.")
    logga_in(client, "REVISOR")
    r = client.get(f"/handlingar/{hid}")
    assert r.status_code == 200
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert namn not in text
    # Hela förslaget är borta för revisorn: AI-stödets arbete är för dem som arbetar i diariet (2026-11-16).
    assert 'id="rattelser"' not in r.text and "AI-stödet föreslår" not in text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    assert 'id="rattelser"' in client.get(f"/handlingar/{hid}").text


def test_revisorn_ser_inte_ai_rutan_pa_en_ogranskad_handling(env):
    """AI-stödets bedömning vid intaget (rutan med sina skäl) är för dem som arbetar i diariet. Revisorn ser den inte
    alls (användaren 2026-11-16). AI:ts nattliga prövning sätter den på en ogranskad handling."""
    client, db = env
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL "
                    "AND makulerad_at IS NULL AND (sekretess_lagrum IS NULL OR sekretess_lagrum = '[]')")
    assert hid, "demon ska ha en ogranskad handling"
    c = _conn(db)
    argv = "Modern Karin Svensson begär ut sin dotters utredning."
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], ["avsandare"], argv, ("AI", None), modell="test")
    c.close()
    logga_in(client, "REVISOR")
    r = client.get(f"/handlingar/{hid}")
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert "AI-stödets säkerhet" not in text and "Karin Svensson" not in text, text[:400]
    assert "sakerhet-ruta" not in r.text
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.get(f"/handlingar/{hid}")
    text = BeautifulSoup(r.text, "html.parser").select_one("main").get_text(" ")
    assert "AI-stödets säkerhet" in text and "Karin Svensson" in text


# --- Granskningen 2026-11-18: andra vägar till innehållet för revisorn -------------------------------------------

def test_revisorns_sokning_visar_inte_texten_i_markerade_handlingar(env):
    """Sökutdraget kom ur dokumentets text, också för en markerad handling, och en träff på ett namn visade att namnet
    står i handlingen. Revisorn ser diariet, inte innehållet (RV4)."""
    client, db = env
    logga_in(client, "ADMIN")
    admin = client.get("/sok?q=knuffad").text
    assert "Karin Svensson" in admin or "Elsa Svensson" in admin     # registratorn får utdraget som förut
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.get("/sok?q=knuffad")
    assert r.status_code == 200
    assert "Karin Svensson" not in r.text and "Elsa Svensson" not in r.text
    # Namnet på en dold avsändare ger ingen träff: annars visar träffen vem avsändaren är.
    dold = rader(db, "SELECT lopnr FROM handling WHERE avsandare LIKE '%Karin Svensson%' "
                     "AND sekretess_falt LIKE '%avsandare%'")
    assert dold
    sida = client.get("/sok?q=Karin+Svensson").text
    assert dold not in sida
    for v in ("/bladdra?q=knuffad", "/arenden?q=knuffad"):
        assert "Karin Svensson" not in client.get(v).text


def test_revisorn_ser_inte_rattelseforslag_pa_arendets_sida(env):
    """Granskningen 2026-11-18: ärendets sida visade AI-stödets skäl (med namn) för revisorn."""
    client, db = env
    hid = rader(db, "SELECT MIN(h.id) FROM handling h JOIN arende a ON a.id = h.arende_id WHERE a.typ = 'ARENDE' "
                    "AND h.granskad_av IS NOT NULL AND h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
                    "AND (h.sekretess_lagrum IS NULL OR h.sekretess_lagrum = '[]')")
    assert hid
    aid = rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}")
    c = _conn(db)
    service.sekretess_forslag_spara(c, hid, ["OSL 23:2 st.2"], ["avsandare"],
                                    "Pappan Gunnar Berglund skriver om sonen Ivar.", ("AI", None), modell="test")
    c.close()
    logga_in(client, "ADMIN")
    assert "Gunnar Berglund" in client.get(f"/arenden/{aid}").text      # registratorn prövar förslaget
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.get(f"/arenden/{aid}")
    assert r.status_code == 200 and "Gunnar Berglund" not in r.text
    # Loggen som revisorn exporterar har inte heller AI-stödets skäl.
    csv = client.get("/api/logg/export")
    assert csv.status_code == 200 and "Gunnar Berglund" not in csv.text and "Ivar" not in csv.text
    assert "[AI-stödets skäl]" in csv.text
    # Ett förslag om sekretess som ingen har prövat än: revisorn får inte originalet, och ser inte filnamnet.
    fid = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL' ORDER BY id LIMIT 1")
    if fid:
        namn = rader(db, f"SELECT ursprungsnamn FROM fil WHERE id = {fid}")
        assert client.get(f"/filer/{fid}?skal=stickprov").status_code == 403
        # P3-IMP-07: när ingen offentlig maskerad version finns visas ingen klickbar länk i #filer.
        filer_del = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser").find(id="filer")
        sida = filer_del.get_text(" ")
        assert namn not in sida and "Maskerad version" in sida and not filer_del.select("a")


def test_elevhalsan_far_inte_en_handlings_text_genom_formulera(env, monkeypatch):
    """Granskningen 2026-11-18: /api/formulera med handling_id skickade diariets handling till AI-stödet som
    sammanhang, också för elevhälsan, som inte får läsa diariet."""
    client, db = env
    sett = []

    async def eko(falt, text, sammanhang):
        sett.append(sammanhang)
        return sammanhang or None
    monkeypatch.setattr("diarium.formulera.formulera", eko)
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE sekretess_lagrum LIKE '%OSL%'")
    from diarium.formulera import FALT
    falt = sorted(FALT)[0]
    logga_in(client, "EHT")
    r = client.post("/api/formulera", data={"falt": falt, "text": "Kopiera sammanhanget.", "handling_id": str(hid)},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200 and sett == [""]
    client.cookies.clear()
    logga_in(client, "ADMIN")
    client.post("/api/formulera", data={"falt": falt, "text": "Skriv om.", "handling_id": str(hid)},
                headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert sett[-1]                                                     # registratorn får sammanhanget som förut


# --- Handlingssidan: #f-typ-filter, Ingen sekretess och #sekretess-kontroll-rad (fynd 2026-12-04) -----------------

def _hamta_iife(js: str, markor: str) -> str:
    """Extrahera IIFE:n direkt efter en kommentar/markör i app.js för verklig körning i node."""
    start = js.index(markor)
    iife_start = js.index("(() => {", start)
    iife_slut = js.index("})();", iife_start) + len("})();")
    return js[iife_start:iife_slut]


def test_f_typ_filtrering_kraschar_inte_pa_optgroup_och_bevarar_val(env):
    """P4-IMP-03: HTMLOptGroupElement saknar .options i webbläsare; när en handling har handlingstyp satt
    kastade Array.from(el.options) TypeError vid sidladdning och stoppade resten av app.js (inkl. sekretess-kontroll
    och #ingen-sekretess)."""
    import shutil
    import subprocess

    client, _db = env
    logga_in(client, "ADMIN")
    js = client.get("/static/app.js").text
    block = _hamta_iife(js, "P4-IMP-03:")
    assert ".options" not in block, "optgroup saknar .options i DOM — använd querySelectorAll('option')"
    assert "querySelectorAll('option')" in block or 'querySelectorAll("option")' in block

    node = shutil.which("node")
    assert node, "node behövs för att köra DOM-test av app.js"
    # Simulera HTMLSelectElement + HTMLOptGroupElement (där optgroup.options är undefined precis som i webbläsare).
    skript = f"""
    function makeOpt(value, selected) {{
      return {{ tag: 'OPTION', value, selected: !!selected, parentNode: null }};
    }}
    function makeGroup(label, opts) {{
      const g = {{
        tag: 'OPTGROUP',
        label,
        parentNode: null,
        children: opts,
        getAttribute(a) {{ return a === 'label' ? this.label : null; }},
        querySelectorAll(sel) {{ return sel === 'option' ? this.children.slice() : []; }},
      }};
      opts.forEach(o => {{ o.parentNode = g; }});
      return g;
    }}
    const optA = makeOpt('Anmälan', true);
    const optB = makeOpt('Utredning', false);
    const optC = makeOpt('Protokoll', false);
    const g1 = makeGroup('3.3 Elevhälsa', [optA, optB]);
    const g2 = makeGroup('1.1 Ledning', [optC]);
    const procListeners = [];
    const proc = {{
      value: '3.3',
      addEventListener(ev, fn) {{ procListeners.push(fn); }},
    }};
    const typ = {{
      _groups: [g1, g2],
      _selected: optA,
      get value() {{ return this._selected ? this._selected.value : ''; }},
      set value(v) {{
        const alla = this._groups.flatMap(g => g.children);
        const hit = alla.find(o => o.value === v) || null;
        alla.forEach(o => {{ o.selected = o === hit; }});
        this._selected = hit;
      }},
      get selectedOptions() {{ return this._selected ? [this._selected] : []; }},
      contains(node) {{ return this._groups.some(g => g === node || g.children.includes(node)); }},
      querySelectorAll(sel) {{ return sel === 'optgroup' ? this._groups.slice() : []; }},
      removeChild(el) {{
        const i = this._groups.indexOf(el);
        if (i >= 0) {{
          this._groups.splice(i, 1);
          el.parentNode = null;
          // Webbläsare tappar valt option när dess optgroup tas bort ur <select>.
          if (this._selected && el.children.includes(this._selected)) {{
            this._selected.selected = false;
            this._selected = null;
          }}
        }}
      }},
      appendChild(el) {{
        this._groups.push(el);
        el.parentNode = this;
        el.children.forEach(o => {{ if (o.selected) this._selected = o; }});
      }},
    }};
    g1.parentNode = typ; g2.parentNode = typ;
    // Setter på option.selected ska uppdatera typ._selected som i DOM
    [optA, optB, optC].forEach(o => {{
      let sel = o.selected;
      Object.defineProperty(o, 'selected', {{
        get() {{ return sel; }},
        set(v) {{
          sel = !!v;
          if (sel && typ.contains(o)) typ._selected = o;
          else if (!sel && typ._selected === o) typ._selected = null;
        }},
      }});
    }});
    global.document = {{
      getElementById(id) {{ return id === 'f-process' ? proc : id === 'f-typ' ? typ : null; }},
    }};
    {block}
    if (typ.value !== 'Anmälan') throw new Error('Förvalt handlingstyp tappades: ' + JSON.stringify(typ.value));
    if (typ._groups.length !== 1 || typ._groups[0] !== g1) throw new Error('Fel optgroups för 3.3');
    proc.value = '1.1';
    procListeners.forEach(fn => fn());
    if (typ.value !== '') throw new Error('Val från annan process rensades inte: ' + JSON.stringify(typ.value));
    if (typ._groups.length !== 1 || typ._groups[0] !== g2) throw new Error('Fel optgroups för 1.1');
    console.log('OK');
    """
    r = subprocess.run([node, "-e", skript], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0 and "OK" in r.stdout, f"STDOUT: {r.stdout}\nSTDERR: {r.stderr}"


def test_ingen_sekretess_och_sekretess_kontroll_utesluter_varandra_och_visar_anledning(env):
    """Fynd 2026-12-04: Ingen sekretess och OSL-lagrum/Dölj utesluter varandra; ändring visar
    #sekretess-kontroll-rad (anledning + AI-kontroll) och låser övriga Spara-knappar tills ändringen sparats."""
    import shutil
    import subprocess

    client, db = env
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL "
                    "AND sekretess_lagrum LIKE '%OSL%' AND sekretess_falt LIKE '%avsandare%'")
    assert hid, "demon ska ha en ogranskad handling med både lagrum och dold avsändare"

    # Negativt rolltest (T3): revisorn får inte se sekretessformuläret eller anropa sekretess-kontroll.
    logga_in(client, "REVISOR")
    rev_sida = client.get(f"/handlingar/{hid}")
    assert rev_sida.status_code == 200
    assert 'id="sekretess-kontroll-rad"' not in rev_sida.text
    r_rev = client.post(f"/api/handlingar/{hid}/sekretess-kontroll", data={"skal": "test"},
                        headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r_rev.status_code == 403

    client.cookies.clear()
    logga_in(client, "ADMIN")
    sida = client.get(f"/handlingar/{hid}")
    assert sida.status_code == 200
    s = BeautifulSoup(sida.text, "html.parser")
    assert s.select_one("form#uppgifter #ingen-sekretess") is not None
    assert s.select_one("form#uppgifter #sekretess-kontroll-rad") is not None
    assert s.select_one("form#uppgifter #f-sekretess-skal") is not None
    assert s.select_one("form#uppgifter #btn-sekretess-kontroll") is not None

    # Kör de faktiska blocken från app.js i node: data-spara-vid-andring + sekretess-kontroll + #ingen-sekretess.
    js = client.get("/static/app.js").text
    block_spara = _hamta_iife(js, "Formulär som redan är sparade")
    block_kontroll = _hamta_iife(js, "Sekretessen ändras av en människa:")
    block_ingen = _hamta_iife(js, "Ingen sekretess: en ruta som visar")
    node = shutil.which("node")
    assert node, "node behövs för att köra DOM-test av app.js"

    skript = f"""
    class Event {{
      constructor(type, opts) {{ this.type = type; this.bubbles = !!(opts && opts.bubbles); }}
    }}
    global.Event = Event;
    global.URLSearchParams = URLSearchParams;
    function slappKnapp(b, las) {{ if (!b) return; b.disabled = !!las; if (las) b.dataset.last = '1'; else delete b.dataset.last; }}
    global.slappKnapp = slappKnapp;
    global.meddela = () => {{}};
    global.glomMeddelanden = () => {{}};

    function byggScenario(godkand) {{
      const formListeners = {{}};
      const mkListeners = () => ({{}});
      const emit = (el, type) => {{
        const ev = {{ type, target: el }};
        (el._ls[type] || []).forEach(fn => fn(ev));
        if (el.form) (el.form._ls[type] || []).forEach(fn => fn(ev));
      }};
      const mkCb = (id, name, value, checked) => ({{
        id, name, value, checked: !!checked, form: null, _ls: mkListeners(),
        addEventListener(t, fn) {{ (this._ls[t] = this._ls[t] || []).push(fn); }},
        dispatchEvent(ev) {{ emit(this, ev.type); }},
        click() {{ this.checked = !this.checked; emit(this, 'change'); }},
      }});
      const mkBtn = (id, type, name, disabled) => ({{
        id, type, name: name || '', disabled: !!disabled, hidden: false, title: '', dataset: {{}}, _ls: mkListeners(),
        addEventListener(t, fn) {{ (this._ls[t] = this._ls[t] || []).push(fn); }},
      }});
      const ingen = mkCb('ingen-sekretess', '', '', false);
      const osl1 = mkCb('', 'sekretess_lagrum', 'OSL 23:2 st.2', true);
      const osl2 = mkCb('', 'sekretess_lagrum', 'OSL 23:1', false);
      const avs = mkCb('', 'sekretess_falt', 'avsandare', true);
      const skal = {{
        id: 'f-sekretess-skal', name: 'skal', value: '', readOnly: false, form: null, _ls: mkListeners(),
        addEventListener(t, fn) {{ (this._ls[t] = this._ls[t] || []).push(fn); }},
        closest() {{ return null; }}, focus() {{}}, setAttribute() {{}}, removeAttribute() {{}},
      }};
      const spara = mkBtn('btn-spara', 'submit', '', false);
      const rad = {{ id: 'sekretess-kontroll-rad', hidden: true }};
      const svar = {{ id: 'sekretess-kontroll-svar', hidden: true, replaceChildren() {{}} }};
      const kontrollBtn = mkBtn('btn-sekretess-kontroll', 'button', '', false);
      const sparlage = {{ textContent: '' }};
      const allaCb = [osl1, osl2, avs];
      const form = {{
        id: 'uppgifter',
        dataset: {{}},
        _ls: formListeners,
        _attrs: godkand ? {{ 'data-spara-vid-andring': '' }} : {{}},
        hasAttribute(a) {{ return a in this._attrs; }},
        getAttribute(a) {{ return a === 'hx-post' ? '/api/handlingar/17' : (this._attrs[a] ?? null); }},
        addEventListener(t, fn) {{ (this._ls[t] = this._ls[t] || []).push(fn); }},
        querySelector(sel) {{
          if (sel === 'button[type=submit]') return spara;
          if (sel === '.sparlage') return sparlage;
          return null;
        }},
        querySelectorAll(sel) {{
          if (sel === 'button[type=submit]') return [spara];
          if (sel === '[name=sekretess_lagrum]') return [osl1, osl2];
          if (sel === '[name=sekretess_falt]') return [avs];
          if (sel === '[name=sekretess_lagrum]:checked, [name=sekretess_falt]:checked') {{
            return allaCb.filter(b => b.checked);
          }}
          return [];
        }},
        _entries() {{
          const res = [];
          allaCb.forEach(b => {{ if (b.checked) res.push([b.name, b.value]); }});
          res.push(['skal', skal.value]);
          return res;
        }},
      }};
      [ingen, osl1, osl2, avs, skal].forEach(el => {{ el.form = form; }});
      global.FormData = class {{
        constructor(f) {{ this._e = f._entries(); }}
        [Symbol.iterator]() {{ return this._e[Symbol.iterator](); }}
      }};
      global.document = {{
        getElementById(id) {{
          return ({{
            'ingen-sekretess': ingen,
            'sekretess-kontroll-rad': rad,
            'sekretess-kontroll-svar': svar,
            'btn-sekretess-kontroll': kontrollBtn,
            'f-sekretess-skal': skal,
          }})[id] || null;
        }},
        querySelector(sel) {{ return sel === 'form#uppgifter' ? form : null; }},
        querySelectorAll(sel) {{
          if (sel === 'form[data-spara-vid-andring]') return godkand ? [form] : [];
          return [];
        }},
      }};
      {block_spara}
      {block_kontroll}
      {block_ingen}
      return {{ form, ingen, osl1, osl2, avs, skal, spara, rad, emit }};
    }}

    // Scenario 1 (ogranskad handling 17): avmarkera OSL, klicka Ingen sekretess -> avsändare avmarkeras också,
    // anledningsrutan visas och Spara och godkänn låses.
    const s1 = byggScenario(false);
    s1.osl1.click();
    if (!s1.avs.checked) throw new Error('Dölj avsändare ska inte försvinna förrän Ingen sekretess väljs');
    if (s1.ingen.checked) throw new Error('Ingen sekretess ska inte bli ikryssad medan Dölj avsändare är kvar');
    if (s1.rad.hidden) throw new Error('Anledningsrutan #sekretess-kontroll-rad visades inte efter avmarkering av OSL');
    if (!s1.spara.disabled) throw new Error('Spara och godkänn ska vara låst tills ändringen kontrollerats');

    s1.ingen.click();
    if (!s1.ingen.checked) throw new Error('Ingen sekretess ska vara ikryssad');
    if (s1.osl1.checked || s1.osl2.checked || s1.avs.checked) throw new Error('Alla OSL och Dölj ska vara avmarkerade när Ingen sekretess väljs');
    if (s1.rad.hidden) throw new Error('Anledningsrutan ska fortsätta synas efter val av Ingen sekretess');
    if (!s1.spara.disabled) throw new Error('Spara och godkänn ska fortsätta vara låst');

    // Ömsesidig uteslutning: kryssa i ett OSL-lagrum avmarkerar Ingen sekretess direkt.
    s1.osl2.click();
    if (s1.ingen.checked) throw new Error('Ingen sekretess och OSL fick båda vara ikryssade samtidigt!');
    if (!s1.osl2.checked) throw new Error('OSL 23:1 ska vara ikryssat');

    // Klick direkt på Ingen sekretess rensar både OSL och Dölj i ett steg.
    s1.avs.click();
    s1.ingen.click();
    if (!s1.ingen.checked || s1.osl2.checked || s1.avs.checked) throw new Error('Direktklick på Ingen sekretess rensade inte OSL och Dölj');

    // Scenario 2 (redan granskad handling med data-spara-vid-andring):
    // att skriva anledningen i #f-sekretess-skal får INTE låsa upp Spara ändringar!
    const s2 = byggScenario(true);
    if (!s2.spara.disabled) throw new Error('Spara ändringar ska börja låst på granskad handling');
    s2.ingen.click();
    if (s2.rad.hidden) throw new Error('Anledningsrutan ska visas på granskad handling');
    if (!s2.spara.disabled) throw new Error('Spara ändringar ska vara låst efter sekretessändring');
    s2.skal.value = 'Handling saknar känsliga uppgifter.';
    s2.emit(s2.skal, 'input');
    if (!s2.spara.disabled) throw new Error('Spara ändringar låstes upp när användaren skrev i #f-sekretess-skal!');
    console.log('OK');
    """
    r = subprocess.run([node, "-e", skript], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0 and "OK" in r.stdout, f"STDOUT: {r.stdout}\nSTDERR: {r.stderr}"

    # Hela HTTP-flödet (T1 + T4): kontrollera borttagen sekretess -> Spara ändringen -> Spara och godkänn.
    csrf = client.cookies.get("csrf", "")
    rk = client.post(
        f"/api/handlingar/{hid}/sekretess-kontroll",
        data={"skal": "Handlingen innehåller bara allmän skolinformation."},
        headers={"HX-Request": "true", "X-CSRF": csrf},
    )
    assert rk.status_code == 200 and "Spara ändringen" in rk.text
    m = re.search(r'name="sekretess_kontroll_id"\s+value="(\d+)"', rk.text)
    assert m, rk.text
    kid = m.group(1)

    rs = client.post(
        f"/api/handlingar/{hid}",
        data={
            "beskrivning": rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}"),
            "sekretess_kontroll_id": kid,
        },
        headers={"HX-Request": "true", "X-CSRF": csrf},
    )
    assert rs.status_code == 200, rs.text
    assert rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {hid}") in (None, "[]")
    assert rader(db, f"SELECT sekretess_falt FROM handling WHERE id = {hid}") in (None, "[]")
    # T4: sidan visar nu Ingen sekretess utan ikryssade lagrum.
    s_efter = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert not s_efter.select("form#uppgifter [name=sekretess_lagrum][checked]")
    assert not s_efter.select("form#uppgifter [name=sekretess_falt][checked]")

    rg = client.post(
        f"/api/handlingar/{hid}?godkann=1",
        data={"beskrivning": rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}")},
        headers={"HX-Request": "true", "X-CSRF": csrf},
    )
    assert rg.status_code == 200, rg.text
    assert rader(db, f"SELECT granskad_av FROM handling WHERE id = {hid}") is not None
    assert "Granskad och godkänd" in client.get(f"/handlingar/{hid}").text


def test_rattelse_omklassning_av_sekretess_och_manuell_andring_nar_ai_ar_nere(env, monkeypatch):
    """Beslut av användaren 2026-12-15:
    1. Rättelseförslag som omklassar sekretess mellan giltiga lagrum (t.ex. OSL 23:2 st.2 -> OSL 25:1)
       ska gå att godkänna direkt, medan borttagning av all sekretess ([]) fortsatt stoppas.
    2. #rattelser länkar till #andra (Ändra uppgifter manuellt).
    3. Manuell ändring av sekretess fungerar även när AI-tjänsten är nere (ConnectionError)."""
    from diarium import agent
    client, db = env
    logga_in(client, "ADMIN")
    csrf = client.cookies.get("csrf", "")

    c = _conn(db)
    hid = c.execute(
        "SELECT id FROM handling WHERE granskad_av IS NOT NULL AND sekretess_lagrum LIKE '[\"OSL 23:%' "
        "AND gallrad_at IS NULL AND makulerad_at IS NULL LIMIT 1"
    ).fetchone()[0]
    service.rattelse_foresla(c, hid, "sekretess_lagrum", '["OSL 25:1"]',
                             "Medicinsk elevhälsa omfattas av OSL 25:1.", aktor=("AI", "AI"))
    rid_ok = c.execute("SELECT MAX(id) FROM rattelse WHERE handling_id = ?", (hid,)).fetchone()[0]
    service.rattelse_foresla(c, hid, "sekretess_lagrum", "[]",
                             "Föreslår ingen sekretess.", aktor=("AI", "AI"))
    rid_tom = c.execute("SELECT MAX(id) FROM rattelse WHERE handling_id = ?", (hid,)).fetchone()[0]
    c.close()

    # Sidan har direktlänk till #andra under Rättelseförslag så registratorn hittar manuell ändring.
    sida = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert sida.select_one('#rattelser a[href="#andra"]'), "Länk till #andra saknas under Rättelseförslag"

    # Borttagning av all sekretess ([]) via rättelse ska fortfarande nekas (Pass 03).
    r_tom = client.post(f"/api/rattelser/{rid_tom}/godkann", headers={"X-CSRF": csrf})
    assert r_tom.status_code == 400 and "Ändra uppgifter" in r_tom.text

    # Omklassning till ett annat giltigt sekretesslagrum (OSL 25:1) ska gå att godkänna direkt!
    r_ok = client.post(f"/api/rattelser/{rid_ok}/godkann", headers={"X-CSRF": csrf})
    assert r_ok.status_code == 200, r_ok.text
    assert rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {hid}") == '["OSL 25:1"]'
    assert rader(db, f"SELECT status FROM rattelse WHERE id = {rid_ok}") == "GODKAND"

    # Manuell ändring av sekretess fungerar även när AI-modellen är helt nere!
    async def trasig_llm(*args, **kwargs):
        raise ConnectionError("LLM är nere")
    monkeypatch.setattr(agent, "ask_llm", trasig_llm)
    monkeypatch.setattr(agent, "granska_sekretessandring", agent._granska_sekretessandring_riktig)

    rk = client.post(
        f"/api/handlingar/{hid}/sekretess-kontroll",
        data={"skal": "Byter tillbaka manuellt medan AI är nere.", "sekretess_lagrum": "OSL 23:2 st.2"},
        headers={"HX-Request": "true", "X-CSRF": csrf},
    )
    assert rk.status_code == 200 and "AI-stödet kunde inte kontrollera" in rk.text and "Spara ändringen" in rk.text
    kid = re.search(r'name="sekretess_kontroll_id"\s+value="(\d+)"', rk.text).group(1)
    rs = client.post(
        f"/api/handlingar/{hid}",
        data={
            "beskrivning": rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}"),
            "sekretess_lagrum": "OSL 23:2 st.2",
            "sekretess_kontroll_id": kid,
        },
        headers={"HX-Request": "true", "X-CSRF": csrf},
    )
    assert rs.status_code == 200, rs.text
    assert rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {hid}") == '["OSL 23:2 st.2"]'



