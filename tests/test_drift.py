"""Drift på flera servrar (docs/plan/2026-11-13_drift_flera_servrar.md): delad modellserver (D1), en väg in för en
extern AI-agent med en egen nyckel (D2) och uppdateringsskriptet (D3)."""
import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time

import httpx
import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401
ROT = os.path.join(os.path.dirname(__file__), "..")


# ---------- D1 delad modellserver ----------

class _Svar:
    status_code = 200
    def raise_for_status(self): pass
    def json(self): return {"choices": [{"message": {"content": "{\"text\": \"t\", \"sammanfattning\": \"s\"}"}}]}


def _fejka_async(monkeypatch, skickat):
    class Klient:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None, json=None):
            skickat.append((headers or {}, json))
            return _Svar()
    monkeypatch.setattr(httpx, "AsyncClient", Klient)


def test_modellservern_far_nyckel_och_modellnamn(monkeypatch):
    """D1: en delad modellserver kan kräva en nyckel och ett modellnamn. Agenten skickar båda när de är satta."""
    from diarium import agent
    skickat = []
    _fejka_async(monkeypatch, skickat)
    monkeypatch.delenv("LOCAL_LLM_KEY", raising=False)
    monkeypatch.delenv("LOCAL_LLM_MODEL", raising=False)
    asyncio.run(agent.ask_llm("fråga"))
    huvud, kropp = skickat[-1]
    assert "Authorization" not in huvud and kropp["model"] == "local"

    monkeypatch.setenv("LOCAL_LLM_KEY", "hemlig-nyckel")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen-delad")
    asyncio.run(agent.ask_llm("fråga"))
    asyncio.run(agent.ask_vision("aGVq", "läs"))
    for huvud, kropp in skickat[-2:]:
        assert huvud["Authorization"] == "Bearer hemlig-nyckel"
        assert kropp["model"] == "qwen-delad"


def test_chatten_planen_och_lagwikin_anvander_samma_installning(monkeypatch):
    """D1: alla vägar till modellen läser samma inställning, inte bara agenten."""
    from diarium import chatt, ihp, lagkallor
    monkeypatch.setenv("LOCAL_LLM_KEY", "hemlig-nyckel")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen-delad")
    skickat = []
    _fejka_async(monkeypatch, skickat)
    asyncio.run(chatt.anropa_llm([{"role": "user", "content": "hej"}], []))

    def post(url, json=None, headers=None, timeout=None):
        skickat.append((headers or {}, json))
        return _Svar()
    monkeypatch.setattr(httpx, "post", post)
    ihp._llm("s", "p", {"type": "object"})
    lagkallor._llm("s", "p")
    assert len(skickat) == 3
    for huvud, kropp in skickat:
        assert huvud.get("Authorization") == "Bearer hemlig-nyckel", kropp
        assert kropp["model"] == "qwen-delad"


# ---------- D2 en extern AI-agent ----------

def _ledig_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def mcp_url(tmp_path, monkeypatch, seedmall):
    import seed_demo
    db = seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall)
    monkeypatch.setenv("DIARIUM_DB", db)
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "demo" / "obj"))
    monkeypatch.delenv("DIARIUM_MCP_NAMN", raising=False)
    import uvicorn
    from diarium import mcp_server as m
    port = _ledig_port()
    monkeypatch.setattr(m.mcp, "_session_manager", None)
    server = uvicorn.Server(uvicorn.Config(m.bygg_app(), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield db, f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    t.join(5)


def _sok(url, nyckel):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async def kor():
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {nyckel}"}) as hc:
            async with streamable_http_client(url, http_client=hc) as (r, w, _):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    return await s.call_tool("sok", {"fraga": "faktura"})
    return asyncio.run(kor())


def _init(*argv):
    from diarium.init import main
    return main(list(argv))


def _status(url, nyckel):
    return httpx.post(url, headers={"Authorization": f"Bearer {nyckel}", "Accept": "application/json, text/event-stream"},
                      json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                          "protocolVersion": "2025-03-26", "capabilities": {},
                          "clientInfo": {"name": "t", "version": "1"}}}).status_code


def test_extern_agent_kommer_inte_in_utan_egen_nyckel(mcp_url, capsys):
    """D2a: vid installationen finns ingen extern nyckel. Ingen annan nyckel än AI-stödets fungerar."""
    db, url = mcp_url
    assert _status(url, "demo-mcp-token") == 200
    assert _status(url, "en-gissad-nyckel") == 401
    assert httpx.post(url, headers={"Authorization": "Basic YTpi"}, json={}).status_code == 401
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM installning WHERE nyckel = 'mcp_token_extern'").fetchone()[0] == 0


def test_extern_nyckel_skapas_loggas_som_extern_och_tas_bort(mcp_url, capsys):
    """D2a-b: en egen nyckel för den externa agenten. Loggen visar vem som frågade, och den externa agentens anrop
    räknas inte som att AI-stödet är igång. Nyckeln går att ta bort, och AI-stödets nyckel fungerar hela tiden."""
    db, url = mcp_url
    capsys.readouterr()
    assert _init("--ny-extern-nyckel") == 0
    ut = capsys.readouterr().out
    nyckel = ut.split("Ny extern MCP-nyckel: ")[1].split()[0]
    assert len(nyckel) >= 32
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    # Nyckeln sparas bara som hash, och loggraden visar inte nyckeln.
    lagrad = c.execute("SELECT varde FROM installning WHERE nyckel = 'mcp_token_extern'").fetchone()[0]
    assert nyckel not in lagrad and len(lagrad) == 64
    assert not c.execute("SELECT 1 FROM audit_logg WHERE COALESCE(efter, '') || COALESCE(orsak, '') LIKE ?",
                         (f"%{nyckel}%",)).fetchone()

    c.execute("UPDATE installning SET varde = '2000-01-01T00:00:00+00:00' WHERE nyckel = 'ai_puls'")
    c.execute("INSERT OR IGNORE INTO installning (nyckel, varde) VALUES ('ai_puls', '2000-01-01T00:00:00+00:00')")
    c.commit()
    fore = c.execute("SELECT MAX(id) FROM audit_logg").fetchone()[0]
    assert not _sok(url, nyckel).isError
    rader = c.execute("SELECT aktor_typ, aktor_id FROM audit_logg WHERE id > ? AND kanal = 'mcp:sok'", (fore,)).fetchall()
    assert [tuple(r) for r in rader] == [("AI", "AI-extern")]
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()[0].startswith("2000"), \
        "den externa agenten får inte visa att AI-stödet är igång"

    fore = c.execute("SELECT MAX(id) FROM audit_logg").fetchone()[0]
    assert not _sok(url, "demo-mcp-token").isError
    rader = c.execute("SELECT aktor_id FROM audit_logg WHERE id > ? AND kanal = 'mcp:sok'", (fore,)).fetchall()
    assert [r[0] for r in rader] == ["AI"]
    assert not c.execute("SELECT varde FROM installning WHERE nyckel = 'ai_puls'").fetchone()[0].startswith("2000")

    capsys.readouterr()
    assert _init("--ta-bort-extern-nyckel") == 0
    assert _status(url, nyckel) == 401
    assert _status(url, "demo-mcp-token") == 200


def test_mcp_nyckeln_kan_inte_sattas_eller_lasas_via_webben(env):
    """D2a: ingen av MCP-nycklarna kan sättas eller läsas via webbens inställningar, inte ens av systemadministratören."""
    from diarium.db import HEMLIGA_INSTALLNINGAR
    assert "mcp_token_extern" in HEMLIGA_INSTALLNINGAR
    client = env[0]
    logga_in(client, "SYSADMIN")
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    for nyckel in ("mcp_token", "mcp_token_extern"):
        r = client.put("/api/installningar", json={nyckel: "a" * 64}, headers=h)
        assert r.status_code == 400 and "MCP-nycklarna" in r.text, r.text
    r = client.get("/api/installningar")
    assert r.status_code == 200 and r.json()
    assert not set(r.json()) & set(HEMLIGA_INSTALLNINGAR)


def test_proxyns_vardnamn_maste_vara_tillatet(tmp_path, monkeypatch, seedmall):
    """D2c: bakom en proxy står skolans namn i Host. Det fungerar bara när namnet står i DIARIUM_MCP_NAMN."""
    import seed_demo
    from starlette.testclient import TestClient
    from diarium import mcp_server as m
    db = seed_demo.seed_kopia(str(tmp_path / "demo"), seedmall)
    monkeypatch.setenv("DIARIUM_DB", db)
    huvud = {"Authorization": "Bearer demo-mcp-token", "Accept": "application/json, text/event-stream",
             "Host": "diarium.skolan.se"}
    kropp = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    for namn, vantat in (("", 421), ("diarium.skolan.se", 200)):
        if namn:
            monkeypatch.setenv("DIARIUM_MCP_NAMN", namn)
        else:
            monkeypatch.delenv("DIARIUM_MCP_NAMN", raising=False)
        monkeypatch.setattr(m.mcp, "_session_manager", None)
        with TestClient(m.bygg_app(), base_url="http://diarium.skolan.se") as k:
            assert k.post("/mcp", headers=huvud, json=kropp).status_code == vantat, namn


def test_mcp_servern_lyssnar_pa_127_om_inget_annat_ar_sagt(monkeypatch):
    """D2c: utan DIARIUM_MCP_HOST lyssnar servern bara lokalt, som förut."""
    from diarium import mcp_server as m
    monkeypatch.delenv("DIARIUM_MCP_HOST", raising=False)
    assert m.lyssna_pa() == "127.0.0.1"
    monkeypatch.setenv("DIARIUM_MCP_HOST", "0.0.0.0")
    assert m.lyssna_pa() == "0.0.0.0"


# ---------- D3 uppdateringsskriptet ----------

def test_uppdateringsskriptet_tar_kopia_fore_bytet():
    """D3b: skriptet är giltigt sh och gör stegen i rätt ordning: kopia, byte, bibliotek, kontroll."""
    vag = os.path.join(ROT, "deploy", "diarium-uppdatera")
    assert subprocess.run(["sh", "-n", vag]).returncode == 0
    text = open(vag, encoding="utf-8").read()
    assert "set -eu" in text
    assert (text.index("diarium sakerhetskopia") < text.index("git checkout") < text.index("uv sync")
            < text.index('curl -fsS "$HALSA"'))


def _git(cwd, *a):
    miljo = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
             "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", *a], cwd=cwd, env=miljo, check=True, capture_output=True, text=True).stdout.strip()


def _stubbar(tmp_path, kopia_ok):
    """Låtsasprogram för diarium, uv, systemctl och curl. De skriver vad de fick göra i logg.txt."""
    stub = tmp_path / "bin"
    stub.mkdir()
    logg = tmp_path / "logg.txt"
    for namn, kropp in (("diarium", f'echo "diarium $*" >> {logg}; exit {0 if kopia_ok else 1}'),
                        ("uv", f'echo "uv $*" >> {logg}'),
                        ("systemctl", f'echo "systemctl $*" >> {logg}'),
                        ("curl", f'echo "curl $*" >> {logg}; echo \'{{"status":"ok"}}\'')):
        (stub / namn).write_text(f"#!/bin/sh\n{kropp}\n")
        (stub / namn).chmod(0o755)
    return stub, logg


@pytest.mark.parametrize("kopia_ok", [True, False])
def test_uppdateringsskriptet_byter_till_senaste_taggen(tmp_path, kopia_ok):
    """D3b: utan argument byter skriptet till den senaste taggen och startar om. Misslyckas kopian ändras ingenting."""
    ursprung = tmp_path / "ursprung"
    ursprung.mkdir()
    _git(ursprung, "init", "-q", "-b", "master")
    for tagg in ("v2026.11.01", "v2026.11.13"):
        (ursprung / "fil.txt").write_text(tagg)
        _git(ursprung, "add", "fil.txt")
        _git(ursprung, "commit", "-q", "-m", tagg)
        _git(ursprung, "tag", tagg)
    (ursprung / "fil.txt").write_text("otestat")
    _git(ursprung, "commit", "-qam", "otestat på master")  # master efter taggen hämtas inte
    kod = tmp_path / "kod"
    _git(tmp_path, "clone", "-q", str(ursprung), str(kod))
    _git(kod, "checkout", "-q", "--detach", "v2026.11.01")
    stub, logg = _stubbar(tmp_path, kopia_ok)
    r = subprocess.run(["sh", os.path.join(ROT, "deploy", "diarium-uppdatera")], capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{stub}:{os.environ['PATH']}", "DIARIUM_KOD": str(kod)})
    steg = logg.read_text()
    if kopia_ok:
        assert r.returncode == 0, r.stdout + r.stderr
        assert _git(kod, "describe", "--tags") == "v2026.11.13"
        assert "systemctl restart diarium-web" in steg and "uv sync --no-dev --frozen" in steg
        assert "To go back: sudo diarium-uppdatera v2026.11.01" in r.stdout
        # En gång till: redan på den senaste.
        r = subprocess.run(["sh", os.path.join(ROT, "deploy", "diarium-uppdatera")], capture_output=True, text=True,
                           env={**os.environ, "PATH": f"{stub}:{os.environ['PATH']}", "DIARIUM_KOD": str(kod)})
        assert r.returncode == 0 and "Already on v2026.11.13" in r.stdout
    else:
        assert r.returncode == 1
        assert "nothing was changed" in r.stderr
        assert _git(kod, "describe", "--tags") == "v2026.11.01"
        assert "uv" not in steg and "systemctl" not in steg
