"""Gate (senior): referensdokumentationen följer koden. Varje webbväg, varje kommando och varje miljövariabel som
koden läser står i docs/reference. Ett test som misslyckas här betyder: skriv in det nya i dokumentationen."""
import glob
import os
import re

ROT = os.path.join(os.path.dirname(__file__), "..")
SRC = os.path.join(ROT, "src", "diarium")


def _doc(namn):
    return open(os.path.join(ROT, "docs", "reference", namn), encoding="utf-8").read()


def test_alla_webbvagar_star_i_http_api():
    doc = _doc("http-api.md")
    saknas = []
    for f in ("api.py", "ui.py"):
        for metod, vag in re.findall(r'@app\.(get|post|put|delete|patch)\("([^"]+)"', open(os.path.join(SRC, f), encoding="utf-8").read()):
            if f"| `{metod.upper()}` | `{vag}` |" not in doc:
                saknas.append(f"{metod.upper()} {vag}")
    assert not saknas, saknas


def test_alla_kommandon_star_i_cli():
    doc = _doc("cli.md")
    pyproject = open(os.path.join(ROT, "pyproject.toml"), encoding="utf-8").read()
    kommandon = re.findall(r"^(diarium-[a-z]+) = ", pyproject, re.M)
    assert kommandon
    assert all(f"## {k}" in doc for k in kommandon), [k for k in kommandon if f"## {k}" not in doc]


def test_alla_miljovariabler_star_i_configuration():
    doc = _doc("configuration.md")
    namn = set()
    for f in glob.glob(os.path.join(SRC, "*.py")):
        text = open(f, encoding="utf-8").read()
        namn |= set(re.findall(r'environ(?:\.get)?[\[(]"([A-Z][A-Z0-9_]+)"', text))
        namn |= set(re.findall(r'\("(DIARIUM_[A-Z_]+)", "', text))  # backup.NYCKLAR
    namn -= {"HOME", "PATH"}
    saknas = sorted(n for n in namn if f"`{n}`" not in doc)
    assert not saknas, saknas


def test_alla_mcp_verktyg_star_i_mcp_tools():
    doc = _doc("mcp-tools.md")
    kod = open(os.path.join(SRC, "mcp_server.py"), encoding="utf-8").read()
    namn = re.findall(r'@mcp\.tool\(name="([a-z_]+)"\)', kod) + re.findall(r'@mcp\.resource\("([^"]+)"\)', kod)
    assert len(namn) > 40
    assert not [n for n in namn if f"`{n}`" not in doc and not any(f"`{n}`" in d for d in [doc])], [n for n in namn if f"`{n}`" not in doc]


def test_alla_moduler_star_i_code_map():
    doc = _doc("code-map.md")
    moduler = [os.path.basename(f) for f in glob.glob(os.path.join(SRC, "*.py")) if not f.endswith("__init__.py")]
    assert not [m for m in moduler if f"`{m}`" not in doc], [m for m in moduler if f"`{m}`" not in doc]
