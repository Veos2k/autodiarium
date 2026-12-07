"""Uppföljningen av slutgranskningen 2026-10-17 (2026-12-07): det som var delvis rättat eller inte rättat.

M5 Godkänn markerade skriver inte över en annans granskning. M7 framtida datum vid ändring. M11 ett mejl som hoppas
över efter tre försök syns för systemadminen. M15 systemadminen ser när kodnyckeln saknas. M17 zip-skyddet räknar alla
filer i paketet. M22 stegnumren har 4,5:1 i alla teman."""
import io
import json
import os
import re
import sqlite3
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

import diarium

sys.path.insert(0, os.path.dirname(__file__))
from test_imap_vakt import FalskImap  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _system_text(client):
    logga_in(client, "SYSADMIN")
    sys_ = BeautifulSoup(client.get("/").text, "html.parser").find(id="fas-system")
    return sys_.get_text(" ", strip=True) if sys_ else ""


def test_m5_godkann_markerade_skriver_inte_over_en_annans_granskning(env):
    client, db = env
    c = _db(db)
    hid, av, at = c.execute("SELECT id, granskad_av, granskad_at FROM handling WHERE granskad_av = 'Rita Registrator' "
                            "AND auto_godkand_at IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
                            "LIMIT 1").fetchone()
    logga_in(client, "BESLUTSFATTARE")
    r = client.post("/api/granska", json={"handling_ids": [hid]}, headers=_csrf(client))
    assert r.status_code == 400 and "redan godkänd" in r.json()["detail"]
    assert tuple(c.execute("SELECT granskad_av, granskad_at FROM handling WHERE id = ?", (hid,)).fetchone()) == (av, at)
    c.close()


def test_m7_datum_i_framtiden_nekas_aven_vid_andring(env):
    client, db = env
    c = _db(db)
    hid, datum = c.execute("SELECT id, COALESCE(inkom_at, upprattad_at) FROM handling WHERE gallrad_at IS NULL "
                           "AND makulerad_at IS NULL AND inkom_at IS NOT NULL AND allman_status = 'ALLMAN' "
                           "AND COALESCE(sekretess_lagrum, '') IN ('', '[]') AND COALESCE(sekretess_falt, '') IN ('', '[]') "
                           "LIMIT 1").fetchone()
    logga_in(client, "ADMIN")
    r = client.post(f"/api/handlingar/{hid}", data={"datum": "2999-01-01T10:00"}, headers=_csrf(client))
    assert r.status_code == 400 and "framtiden" in r.json()["detail"]
    assert c.execute("SELECT COALESCE(inkom_at, upprattad_at) FROM handling WHERE id = ?", (hid,)).fetchone()[0] == datum
    igar = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT09:00")
    r = client.post(f"/api/handlingar/{hid}", data={"datum": igar}, headers=_csrf(client))
    assert r.status_code < 300, r.text
    c.close()


def test_m11_mejl_som_hoppas_over_syns_for_systemadminen(env, tmp_path, monkeypatch):
    client, db = env
    from diarium import watch
    from diarium.store import Store

    def trasig(*a, **k):
        raise ValueError("trasigt mejl")
    monkeypatch.setattr(watch, "ingest", trasig)
    conn = watch.connect(db)
    store = Store(str(tmp_path / "obj"))
    for _ in range(3):
        senaste, _n = watch._imap_hamta(conn, store, FalskImap([5], uidnext=6), 4)
    assert senaste == 5, "efter tre försök går vakten vidare"
    conn.close()
    text = _system_text(client)
    assert "1 mejl kunde inte läsas in" in text and "brevlådan" in text
    logga_in(client, "ADMIN")
    assert BeautifulSoup(client.get("/").text, "html.parser").find(id="fas-system") is None


def test_m15_systemadminen_ser_nar_kodnyckeln_saknas(env, monkeypatch):
    client, _ = env
    monkeypatch.delenv("DIARIUM_KOD_NYCKEL", raising=False)
    assert "DIARIUM_KOD_NYCKEL" in _system_text(client)
    monkeypatch.setenv("DIARIUM_KOD_NYCKEL", "en-lang-hemlig-nyckel")
    client.cookies.clear()
    assert "DIARIUM_KOD_NYCKEL" not in _system_text(client)


def test_m17_zipskyddet_raknar_alla_filer_i_paketet():
    from diarium import intake
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:document/>")
        z.writestr("customXml/stor.bin", b"\0" * (intake.ZIP_MAX_OKOMPRIMERAT + 1))
    assert intake._zip_safe_read(buf.getvalue(), ["word/document.xml"]) is None


def _lum(h):
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(int(h[1:3], 16) / 255) + 0.7152 * f(int(h[3:5], 16) / 255) + 0.0722 * f(int(h[5:7], 16) / 255)


def _blanda(a, b, p):
    return "#" + "".join(f"{round(p * int(a[i:i + 2], 16) + (1 - p) * int(b[i:i + 2], 16)):02x}" for i in (1, 3, 5))


def test_m22_stegnumren_har_god_kontrast_i_alla_teman():
    """Stegnumret (.fas-nr) har texten var(--text) på fasens färg blandad med ytan. Alla blandningar, i alla teman."""
    rot = Path(diarium.__file__).parent
    css = (rot / "static" / "app.css").read_text(encoding="utf-8")
    ui = (rot / "ui.py").read_text(encoding="utf-8")
    ljus = dict(re.findall(r"--fas-(\w+):\s*(#[0-9a-f]{6})", css.split(":root {", 1)[1].split("}", 1)[0]))
    mork = dict(re.findall(r"--fas-(\w+):(#[0-9a-f]{6})", ui))
    procent = {int(p) for regel in re.findall(r"[^}]*\.fas-nr[^{]*\{[^}]*\}", css)
               for p in re.findall(r"color-mix\(in srgb, var\(--fas-farg\) (\d+)%, var\(--surface\)\)", regel)}
    assert procent
    teman = json.loads((rot / "content" / "teman.json").read_text(encoding="utf-8"))["teman"]
    fel = []
    for t in teman:
        f = t["farger"]
        for fas, farg in (mork if t["mork"] else ljus).items():
            if fas == "farg":
                continue
            for p in procent:
                yta = _blanda(farg, f["surface"], p / 100)
                x, y = sorted((_lum(f["text"]), _lum(yta)), reverse=True)
                if (x + 0.05) / (y + 0.05) < 4.5:
                    fel.append(f"{t['id']} {fas} {p}%")
    assert not fel, fel
    assert ".att-gora-fas.tom { opacity" not in css, "genomskinligheten sänker kontrasten igen"
