"""Agent loop: connects to MCP server, classifies inkorg."""
import os
import json
import time
import asyncio
import argparse

from mcp.client.streamable_http import streamablehttp_client
from mcp import ClientSession

def bygg_systemprompt(handbok_text, sekretess_text, ihp_text, tagg_text):
    """Bygg systemprompt med spelboken för klassning."""
    from .katalog import ladda_uppdrag
    uppdrag = ladda_uppdrag()
    klassning = uppdrag["klassning"]
    
    return f"""# Diarium AI Agent

Du är en AI-agent som klassar inkommande handlingar i ett svenskt diarium.

## Klassning (spelbok)
{klassning}

## Manual (handbok)
{handbok_text}

## Sekretesskatalog
{sekretess_text}

## Informationshanteringsplan
{ihp_text}

## Taggar (välj 1–6 slugs: dokumenttyp, ämne, verksamhet, gärna kanal)
{tagg_text}

## Svarsformat
Returnera JSON med: avsikt, allman_status, process_kod, riktning, datum,
avsandare, mottagare, beskrivning, sekretess_lagrum, sekretess_falt, larm.

larm är null eller en av: krankning, hot, vald, oro, skyddad_identitet.
taggar: 1–6 slugs ur listan Taggar ovan. Aldrig namn eller känsliga ord.

När du sätter ett larm, ange alltid sekretess_lagrum med motivering.
OSL 23:2 st.2 gäller för uppgifter om enskilda.
Rätt och fel: Larm utan lagrum eller motivering godkänns inte."""


def get_mcp_token():
    """Get MCP token from env."""
    return os.environ.get("DIARIUM_MCP_TOKEN", "")


def get_llm_url():
    """Get local LLM URL from env."""
    return os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:8080")


def klassa_schema(lagrum, processer, taggar=()):
    """JSON-schema med enums från serverns resurser; llama.cpp tvingar formen via grammatik."""
    s = lambda *v: {"type": "string", "enum": list(v)}
    return {
        "type": "object",
        "properties": {
            "avsikt": s("inkommen_handling", "tf_begaran", "gdpr_begaran", "ej_allman"),
            "allman_status": s("ALLMAN", "RINGA_BETYDELSE", "EJ_ALLMAN", "FORE_2027"),
            "process_kod": s(*processer),
            "riktning": s("INKOMMEN", "UPPRATTAD"),
            "datum": {"type": "string"},
            "avsandare": {"type": "string"},
            "mottagare": {"type": "string"},
            "beskrivning": {"type": "string", "maxLength": 80},
            "sekretess_lagrum": {"type": "array", "items": s(*lagrum)},
            "sekretess_falt": {"type": "array", "items": s("avsandare", "mottagare", "beskrivning")},
            "motivering": {"type": "string"},
            "larm": {"anyOf": [s("krankning", "hot", "vald", "oro", "skyddad_identitet"), {"type": "null"}]},
            "taggar": {"type": "array", "items": s(*taggar), "maxItems": 6} if taggar else {"type": "array", "maxItems": 0},
        },
        "required": ["avsikt", "allman_status", "process_kod", "riktning", "datum", "avsandare",
                     "mottagare", "beskrivning", "sekretess_lagrum", "sekretess_falt", "motivering", "larm", "taggar"],
    }


async def ask_llm(prompt, system_prompt=None, schema=None):
    """Ask the local LLM via OpenAI-compatible API."""
    import httpx
    url = get_llm_url()
    headers = {"Content-Type": "application/json"}

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    body = {
        "model": "local",
        "messages": messages,
        "temperature": 0,
        "response_format": ({"type": "json_schema", "json_schema": {"name": "klassa", "schema": schema}}
                            if schema else {"type": "json_object"})
    }

    async with httpx.AsyncClient(timeout=300) as client:
        resp = await client.post(f"{url}/v1/chat/completions", headers=headers, json=body)
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)


async def process_inkorg_once(token, llm_func=None):
    """Process all items in inkorg once."""
    mcp_url = os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:8765/mcp")

    if llm_func is None:
        llm_func = ask_llm

    headers = {"Authorization": f"Bearer {token}"}

    async with streamablehttp_client(mcp_url, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Read manual resources
            try:
                handbok = await session.read_resource("manual://handbok")
                handbok_text = handbok.contents[0].text if handbok.contents else ""
            except Exception as e:
                print(f"Failed to read handbok: {e}")
                handbok_text = ""

            try:
                sekretess = await session.read_resource("manual://sekretesskatalog")
                sekretess_text = sekretess.contents[0].text if sekretess.contents else ""
            except Exception as e:
                print(f"Failed to read sekretesskatalog: {e}")
                sekretess_text = ""

            try:
                ihp = await session.read_resource("manual://ihp")
                ihp_text = ihp.contents[0].text if ihp.contents else ""
            except Exception as e:
                print(f"Failed to read ihp: {e}")
                ihp_text = ""

            # Godkända taggar blir enum i schemat: modellen kan inte hitta på taggar.
            tagg_res = await session.call_tool("tagg_lista", {})
            if tagg_res.isError:
                raise RuntimeError(f"tagg_lista misslyckades: {tagg_res.content}")
            # FastMCP kan ge en lista som ett block eller ett block per element.
            delar = [json.loads(c.text) for c in tagg_res.content]
            tagg_rader = delar[0] if len(delar) == 1 and isinstance(delar[0], list) else delar
            if isinstance(tagg_rader, dict):
                tagg_rader = tagg_rader.get("result", [])
            slugs = [t["slug"] for t in tagg_rader if t.get("slug")]
            tagg_text = "\n".join(f"- {t['slug']}: {t['namn']} ({t['facett']})" for t in tagg_rader)

            if llm_func is ask_llm:
                import functools
                llm_func = functools.partial(ask_llm, schema=klassa_schema(
                    list(json.loads(sekretess_text or "{}")), list(json.loads(ihp_text or "{}")), slugs))

            system_prompt = bygg_systemprompt(handbok_text, sekretess_text, ihp_text, tagg_text)

            # List inkorg
            result = await session.call_tool("inkorg_lista", {})
            if result.isError:
                print(f"inkorg_lista error: {result.content[0].text}")
                return

            inkorg_text = result.content[0].text
            try:
                inkorg = json.loads(inkorg_text)
            except json.JSONDecodeError:
                import ast
                inkorg = ast.literal_eval(inkorg_text)

            # Handle single dict or list
            if isinstance(inkorg, dict):
                inkorg = [inkorg]

            for item in inkorg:
                handling_id = item.get("id")
                if not handling_id:
                    continue

                # Get handling
                result = await session.call_tool("handling_hamta", {"id": handling_id})
                if result.isError:
                    print(f"handling_hamta error: {result.content[0].text}")
                    continue

                handling_text = result.content[0].text
                try:
                    handling = json.loads(handling_text)
                except json.JSONDecodeError:
                    import ast
                    handling = ast.literal_eval(handling_text)

                # Ask LLM
                prompt = f"""Klassa denna handling:
{json.dumps(handling, ensure_ascii=False, default=str)}"""

                try:
                    klassa_result = await llm_func(prompt, system_prompt)
                except Exception as e:
                    print(f"LLM error for handling {handling_id}: {e}")
                    try:
                        await session.call_tool("notifiera", {
                            "roll": "ADMIN",
                            "handling_id": handling_id,
                            "skal": "klassning_misslyckades"
                        })
                    except Exception:
                        pass
                    continue

                # Sök mallar för beskrivning
                doc_typ = klassa_result.get("beskrivning", "")[:20]
                try:
                    mall_result = await session.call_tool("mall_sok", {"fraga": doc_typ})
                    mall_text = mall_result.content[0].text
                except Exception:
                    mall_text = "[]"
                
                # Sök prejudikat (tidigare liknande klassningar)
                try:
                    prejudikat_result = await session.call_tool("prejudikat_sok", {"handling_id": handling_id})
                    prejudikat_text = prejudikat_result.content[0].text
                except Exception:
                    prejudikat_text = "[]"
                
                # Call handling_klassa
                args = {
                    "id": handling_id,
                    "avsikt": klassa_result.get("avsikt", "inkommen_handling"),
                    "allman_status": klassa_result.get("allman_status", "ALLMAN"),
                    "process_kod": klassa_result.get("process_kod", "9.9"),
                    "riktning": klassa_result.get("riktning", "INKOMMEN"),
                    "datum": klassa_result.get("datum", ""),
                    "avsandare": klassa_result.get("avsandare", ""),
                    "mottagare": klassa_result.get("mottagare", ""),
                    "beskrivning": klassa_result.get("beskrivning", ""),
                    "sekretess_lagrum": klassa_result.get("sekretess_lagrum", []),
                    "sekretess_falt": klassa_result.get("sekretess_falt", []),
                    "motivering": klassa_result.get("motivering", ""),
                    "larm": klassa_result.get("larm"),
                }
                
                # Torkörning först
                try:
                    check_result = await session.call_tool("klassa_kontrollera", args)
                    check_text = check_result.content[0].text
                    try:
                        check_data = json.loads(check_text)
                        if not check_data.get("ok", False):
                            print(f"Torkörning fel: {check_data.get('fel', [])}")
                    except json.JSONDecodeError:
                        pass
                except Exception:
                    pass
                
                try:
                    result = await session.call_tool("handling_klassa", args)
                    if result.isError:
                        raise ValueError(result.content[0].text)
                except ValueError as e:
                    # Retry once with error message
                    print(f"Server error, retrying: {e}")
                    try:
                        retry_prompt = prompt + f"\n\nServer error: {e}. Correct and retry."
                        klassa_result = await llm_func(retry_prompt, system_prompt)
                        args.update({
                            "avsikt": klassa_result.get("avsikt", "inkommen_handling"),
                            "allman_status": klassa_result.get("allman_status", "ALLMAN"),
                            "process_kod": klassa_result.get("process_kod", "9.9"),
                            "riktning": klassa_result.get("riktning", "INKOMMEN"),
                            "datum": klassa_result.get("datum", ""),
                            "avsandare": klassa_result.get("avsandare", ""),
                            "mottagare": klassa_result.get("mottagare", ""),
                            "beskrivning": klassa_result.get("beskrivning", ""),
                            "sekretess_lagrum": klassa_result.get("sekretess_lagrum", []),
                            "sekretess_falt": klassa_result.get("sekretess_falt", []),
                            "larm": klassa_result.get("larm")
                        })
                        result = await session.call_tool("handling_klassa", args)
                        if result.isError:
                            raise ValueError(result.content[0].text)
                    except Exception as e2:
                        print(f"Retry failed: {e2}")
                        try:
                            await session.call_tool("notifiera", {
                                "roll": "ADMIN",
                                "handling_id": handling_id,
                                "skal": "klassning_misslyckades"
                            })
                        except Exception:
                            pass
                        continue
                
                # Sätt taggar (från LLM)
                try:
                    taggar = klassa_result.get("taggar", [])
                    if taggar:
                        tagg_satt_result = await session.call_tool("tagg_satt", {"handling_id": handling_id, "taggar": taggar})
                        if tagg_satt_result.isError:
                            print(f"tagg_satt fel: {tagg_satt_result.content}")
                except Exception as e:
                    print(f"tagg_satt undantag: {e}")

                # Check for larm
                larm = klassa_result.get("larm")
                if larm:
                    try:
                        await session.call_tool("notifiera", {
                            "roll": "BESLUTSFATTARE",
                            "handling_id": handling_id,
                            "skal": larm
                        })
                    except Exception:
                        pass

                # Check if begäran
                avsikt = klassa_result.get("avsikt", "")
                if avsikt in ("tf_begaran", "gdpr_begaran"):
                    typ = "GDPR" if avsikt == "gdpr_begaran" else "TF"
                    try:
                        await session.call_tool("begaran_skapa", {
                            "kalla_handling_id": handling_id,
                            "text": klassa_result.get("beskrivning", ""),
                            "kanal": "AUTO",
                            "typ": typ
                        })
                    except Exception as e:
                        print(f"begaran_skapa error: {e}")

                print(f"Classified handling {handling_id}")


async def main():
    """Main agent loop."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Process once and exit")
    args = parser.parse_args()

    token = get_mcp_token()
    if not token:
        print("DIARIUM_MCP_TOKEN not set")
        return

    interval = int(os.environ.get("AGENT_INTERVAL", "60"))

    if args.once:
        await process_inkorg_once(token)
        return

    while True:
        try:
            await process_inkorg_once(token)
        except Exception as e:
            print(f"Agent loop error: {e}")
        time.sleep(interval)


def run():
    """Sync entry point for script."""
    asyncio.run(main())


if __name__ == "__main__":
    run()
