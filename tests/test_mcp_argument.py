"""Gate (senior): MCP-verktygen tar emot det som agenten skickar över nätet, även null i frivilliga fält.

Testerna i övrigt anropar verktygens funktioner direkt och hoppar över argumentkontrollen.
Den riktiga modellen skickar "larm": null när inget larm finns (schemat i agent.klassa_schema tillåter det).
"""
import inspect

from diarium.mcp_server import mcp


def _modell(namn):
    return mcp._tool_manager._tools[namn].fn_metadata.arg_model


def test_klassa_tar_emot_larm_null():
    for namn in ("handling_klassa", "klassa_kontrollera"):
        _modell(namn).model_validate({
            "id": 1, "avsikt": "inkommen_handling", "allman_status": "ALLMAN", "process_kod": "9.9",
            "riktning": "INKOMMEN", "datum": "2026-09-24", "avsandare": "A", "mottagare": "B",
            "beskrivning": "Test", "sekretess_lagrum": None, "sekretess_falt": None, "motivering": None, "larm": None,
        })


def test_alla_frivilliga_argument_tar_emot_null():
    for namn, verktyg in mcp._tool_manager._tools.items():
        for p in inspect.signature(verktyg.fn).parameters.values():
            if p.default is None:
                modell = _modell(namn)
                falt = modell.model_fields[p.name]
                assert not falt.is_required(), (namn, p.name)
                # null ska gå igenom, precis som att utelämna fältet
                kraver = {n: f for n, f in modell.model_fields.items() if f.is_required()}
                prov = {n: _prov(f) for n, f in kraver.items()}
                prov[p.name] = None
                modell.model_validate(prov)


def _prov(f):
    t = str(f.annotation)
    if "int" in t:
        return 1
    if "list" in t:
        return []
    if "dict" in t:
        return {}
    if "bool" in t:
        return False
    return "x"
