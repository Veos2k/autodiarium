"""Genomgången 2026-12-05, G33–G40 och G49 (docs/plan/2026-12-05_genomgang_fel.md): ord som säger vad som händer,
val som består, dörrar som saknades och UTC-markering i säkerhetskopians filnamn. Allt via HTTP (AGENTS.md T1)."""
import json
import os
import re
import shutil
import subprocess
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_backup_jobb import _kor, _mapp  # noqa: E402
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402
from test_elevarende_p0 import env, logga_in, rader  # noqa: E402,F401


def _soup(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text[:300]
    return BeautifulSoup(r.text, "html.parser")


def _hamta_iife(js, markor):
    start = js.index(markor)
    iife_start = js.rindex("(() => {", 0, start)
    return js[iife_start:js.index("})();", start) + len("})();")]


def _node(skript):
    node = shutil.which("node")
    assert node, "node behövs för att köra app.js"
    r = subprocess.run([node, "-e", skript], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0 and "OK" in r.stdout, f"STDOUT: {r.stdout}\nSTDERR: {r.stderr}"


def test_g33_g34_g35_g40_admin_js_taggar_och_epost(env, monkeypatch):
    """Samlar G33 (urkryssad grön rad), G34 (sekretesskontroll i app.js + service), G35 (taggförslag + T3) och G40 (epost)."""
    from diarium import service
    from diarium.db import connect
    monkeypatch.delenv("DIARIUM_SMTP_HOST", raising=False)
    client, db = env
    logga_in(client, "ADMIN")
    s_idag = _soup(client, "/")

    # G35: taggförslag visar diarienummer, inga förslag utan handling.
    tab = s_idag.select_one("table#taggforslag")
    assert "Simundervisning" not in tab.get_text(), "förslaget utan handling ska inte visas"
    assert "Ingen handling" not in tab.get_text()
    lankar = tab.select("td.tagg-kallor a")
    assert lankar and all(re.search(r"\d{4}-\d{4}", a.get_text()) for a in lankar), [a.get_text() for a in lankar]
    # Ändrat medvetet (beslut av användaren 2026-12-21, docs/plan/2026-12-21_idag_flikar.md, IF6):
    # Taggförslagen ligger nu direkt i fliken 1 Ta emot (#att-gora #fas-in) utan duplicerad hopplänk.
    assert s_idag.select_one("#att-gora #fas-in table#taggforslag") is not None
    assert f"{len(tab.select('tbody tr'))} förslag" in s_idag.select_one("#att-gora #taggar-kort").get_text(" ", strip=True)

    # G33 + G34: service-kontroll + båda app.js-IIFE:erna i ett enda Node-anrop.
    ikryssade = [i["value"] for i in s_idag.select("#granska-form input.granska-check[checked]")]
    assert ikryssade, "seeden har gröna rader i Att granska"
    hid = rader(db, "SELECT MIN(id) FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL")
    uid = str(rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1"))
    c = connect(db)
    try:
        service.handling_andra(c, hid, {"sekretess_lagrum": ["OSL 23:1"]}, aktor=("ANVANDARE", uid))
        raise AssertionError("ändringen ska kräva kontrollen")
    except ValueError as e:
        assert str(e).index("Låt AI-stödet kontrollera") < str(e).index("Spara ändringen"), "först kontrollen, sedan sparar man"
    finally:
        c.close()

    js = client.get("/static/app.js").text
    block_g33 = _hamta_iife(js, "G33 (rita-U1")
    block_g34 = _hamta_iife(js, "Sekretessen ändras av en människa:")
    _node(f"""
    (async () => {{
      // G33: urkryssad grön rad förblir urkryssad efter omladdning.
      {{
        const lagrat = {{}};
        global.sessionStorage = {{ getItem: k => lagrat[k] ?? null, setItem: (k, v) => {{ lagrat[k] = String(v); }} }};
        function ladda() {{
          const lyss = {{}};
          const rutor = {json.dumps(ikryssade)}.map(v => ({{ value: v, checked: true,
            matches: sel => sel === 'input.granska-check' }}));
          const knapp = {{ disabled: false, textContent: '', classList: {{ toggle() {{}} }}, removeAttribute() {{}} }};
          const form = {{ querySelectorAll: sel => sel.endsWith(':checked') ? rutor.filter(r => r.checked) : rutor }};
          global.document = {{
            readyState: 'complete',
            addEventListener: (ev, fn) => {{ (lyss[ev] = lyss[ev] || []).push(fn); }},
            getElementById: id => id === 'granska-form' ? form : id === 'btn-godkann-markerade' ? knapp : null,
            querySelectorAll: sel => sel === '#granska-form input.granska-check' ? rutor : [],
          }};
          {block_g33}
          return {{ rutor, knapp, andra: r => {{ lyss.change.forEach(fn => fn({{ target: r }})); }} }};
        }}
        let sida = ladda();
        sida.rutor[0].checked = false;
        sida.andra(sida.rutor[0]);
        sida = ladda();
        if (sida.rutor[0].checked) throw new Error('den urkryssade raden blev ikryssad igen');
        if (sida.rutor.slice(1).some(r => !r.checked)) throw new Error('de andra gröna ska vara ikryssade');
        if (sida.knapp.textContent !== 'Godkänn markerade ({len(ikryssade) - 1})') throw new Error(sida.knapp.textContent);
        sida.rutor[0].checked = true;
        sida.andra(sida.rutor[0]);
        sida = ladda();
        if (!sida.rutor[0].checked) throw new Error('ikryssad igen ska bestå');
      }}

      // G34: svaret visas vid formuläret och knapparna säger rätt före/efter kontrollen.
      {{
        global.slappKnapp = (b, las) => {{ b.disabled = !!las; }};
        global.meddela = () => {{}}; global.glomMeddelanden = () => {{}};
        const ls = el => {{ el._ls = {{}}; el.addEventListener = (t, fn) => {{ (el._ls[t] = el._ls[t] || []).push(fn); }};
                           el.emit = (t, ev) => (el._ls[t] || []).forEach(fn => fn(ev || {{ target: el }})); return el; }};
        const ruta = {{ open: false }};
        const lagrum = {{ name: 'sekretess_lagrum', value: 'OSL 23:1', checked: false }};
        const spara = {{ name: '', type: 'submit', disabled: false, title: '', dataset: {{}} }};
        const svar = {{ hidden: true, innerHTML: '', sett: false, replaceChildren() {{ this.innerHTML = ''; }},
                        querySelector: () => ({{ textContent: 'AI-stödet instämmer.' }}), }};
        global.rulla = el => {{ el.sett = true; }};
        const rad = {{ hidden: true }};
        const knapp = ls({{ hidden: false, disabled: false }});
        const skal = ls({{ value: '', readOnly: false, closest: () => null, focus() {{}}, setAttribute() {{}}, removeAttribute() {{}} }});
        const form = ls({{ dataset: {{}}, closest: s => s === 'details' ? ruta : null, hasAttribute: () => false,
          getAttribute: () => '/api/handlingar/1',
          querySelectorAll: s => s === 'button[type=submit]' ? [spara] : (lagrum.checked ? [lagrum] : []) }});
        global.FormData = class {{}};
        global.document = {{ cookie: '', querySelector: s => s === 'form#uppgifter' ? form : null,
          getElementById: id => ({{ 'sekretess-kontroll-rad': rad, 'sekretess-kontroll-svar': svar,
                                   'btn-sekretess-kontroll': knapp, 'f-sekretess-skal': skal }})[id] || null }};
        const chatten = [];
        global.window = {{ diariumAiChatt: {{ starta() {{}}, klar: (id, t) => chatten.push(t), fel: (id, t) => chatten.push(t) }} }};
        global.fetch = async () => ({{ ok: true, text: async () => '<p>AI-stödet instämmer.</p><button name="sekretess_kontroll_id">Spara ändringen</button>' }});
        {block_g34}
        lagrum.checked = true;
        form.emit('change', {{ target: lagrum }});
        if (!spara.disabled) throw new Error('Spara ska vara låst före kontrollen');
        if (spara.title !== 'Låt AI-stödet kontrollera först') throw new Error('före kontrollen: ' + spara.title);
        ruta.open = false;
        skal.value = 'Uppgifter om elevens hälsa.';
        await knapp.emit('click');
        await new Promise(r => setTimeout(r, 0));
        if (!ruta.open || svar.hidden || !svar.sett) throw new Error('svaret ska synas vid formuläret');
        if (spara.title !== 'Klicka Spara ändringen i AI-stödets svar först') throw new Error('efter kontrollen: ' + spara.title);
        if (!chatten[0].includes('under anledningen')) throw new Error(chatten[0]);
      }}
      console.log('OK');
    }})().catch(e => {{ console.error(e); process.exit(1); }});
    """)

    # G40 e-post: placeholders och 409-vägledning.
    epost = _soup(client, "/installningar").find(id="epost")
    assert "smtp.office365.com" in epost.get_text()
    for falt in ("smtp_host", "smtp_port", "imap_host"):
        assert epost.find(id=falt)["placeholder"].startswith("till exempel "), falt
    r = client.post("/api/installningar/epost/prov", headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 409 and "Fyll i E-postserver ovan och klicka Bekräfta ändringarna" in r.text

    # G35 negativt (T3): beslutsfattaren ser inte taggförslagen.
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert _soup(client, "/").select_one("table#taggforslag") is None


def test_g38_g39_elevarende_process_och_styrelsens_styrdokument(env):
    """G38 (formulärshandling får process 3.3) och G39 (styrdokument som väntar på styrelsens underskrift)."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "INFORMERA_REKTOR")
    assert skicka(client, aid, uid, INFORMERA).status_code == 200
    hid = json.loads(rader(db, "SELECT data FROM arende_uppgift WHERE id = ?", (uid,)))["handling_id"]
    assert rader(db, "SELECT process_kod FROM handling WHERE id = ?", (hid,)) == "3.3"

    logga_in(client, "ADMIN")
    rad = _soup(client, "/").find("a", href=f"/handlingar/{hid}")
    assert rad is None or "saknar process" not in rad.parent.get_text(), "inte saknar process i Att granska"

    r = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    # Styrdokument som styrelsen skriver under står under Att besluta sedan styrelsens rum S7 (B5, beslut av användaren
    # 2026-12-14), inte under Att göra; listan på samma sida har dem en gång.
    rad = next(li for li in _soup(client, "/huvudman").select("#att-besluta-lista li")
               if "Rutin: begäran om allmän handling" in li.get_text())
    assert "väntar på styrelsens underskrift" in rad.get_text() and "ärende" not in rad.get_text()
    assert client.get(rad.a["href"]).status_code == 200

    client.cookies.clear()
    logga_in(client, "HUVUDMAN")
    rad = next(li for li in _soup(client, "/huvudman").select("#huvudman-att-gora li")
               if "Rutin: begäran om allmän handling" in li.get_text())
    # Styrelsen når dokumentets sida sedan styrelsens rum S1 (B1, beslut av användaren 2026-12-14); förut fick den bara
    # styrelsepaketet. Paketet finns kvar på översikten.
    assert rad.a["href"] == "/installningar/styrdokument/rutin_begaran#beslut" and client.get(rad.a["href"]).status_code == 200
    assert "Plan mot kränkande behandling" not in _soup(client, "/huvudman").select_one("#att-gora").get_text()


def test_g40_g49_sakerhetskopia_moln_och_utc(env, monkeypatch, tmp_path):
    """G40 (molnkopia av tills molntjänst och nyckel finns) och G49 (kopians namn anger UTC)."""
    from diarium import backup
    from diarium.db import connect
    for k in ("DIARIUM_BACKUP_FJARR", "DIARIUM_BACKUP_MOTTAGARE"):
        monkeypatch.delenv(k, raising=False)
    client, db = env
    logga_in(client, "SYSADMIN")
    assert not _soup(client, "/sakerhetskopia").find(id="backup_skicka").has_attr("checked")
    c = connect(db)
    try:
        assert "Ingen kopia skickas utanför huset: välj molntjänst och nyckel." in backup.oversikt(c)["varningar"]
        monkeypatch.setenv("DIARIUM_BACKUP_FJARR", "gdrive-krypterad:diarium")
        monkeypatch.setenv("DIARIUM_BACKUP_MOTTAGARE", "ABCD")
        assert backup.varde(c, "backup_skicka") == "1", "inställt på servern: kopian skickas som förut"
        backup.spara(c, "backup_skicka", "0", aktor_id="1")
        assert backup.varde(c, "backup_skicka") == "0", "eget val gäller"
    finally:
        c.close()

    # G49: kopians filnamn säger att tiden är i UTC.
    for k in ("DIARIUM_BACKUP_FJARR", "DIARIUM_BACKUP_MOTTAGARE"):
        monkeypatch.delenv(k, raising=False)
    _mapp(db, tmp_path, backup_skicka="0")
    namn = _kor(db, "KOPIA")["resultat"]["kopia"]
    s = _soup(client, "/sakerhetskopia")
    rad = next(sm for sm in s.find_all("small") if namn in sm.get_text())
    assert "UTC" in rad.get_text(), rad
