"""Agent loop: connects to MCP server, classifies inkorg."""
import os
import json
import time
import asyncio
import httpx

from .db import connect, logg


def get_mcp_token():
    """Get MCP token from env."""
    return os.environ.get("DIARIUM_MCP_TOKEN", "")


def get_llm_url():
    """Get local LLM URL from env."""
    return os.environ.get("LOCAL_LLM_URL", "http://127.0.0.1:8080")


def ask_llm(prompt, system_prompt=None):
    """Ask the local LLM via OpenAI-compatible API."""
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
        "response_format": {"type": "json_object"}
    }

    with httpx.Client(timeout=30) as client:
        resp = client.post(f"{url}/v1/chat/completions", headers=headers, json=body)
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)


async def mcp_tool_call(token, tool_name, args):
    """Call an MCP tool via streamable HTTP."""
    url = os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:8765")

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "text/event-stream"
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": args
                }
            }
        )
        return resp


async def process_inkorg(token, llm_func=None):
    """Process all items in inkorg."""
    if llm_func is None:
        llm_func = ask_llm

    try:
        # Get inkorg
        resp = await mcp_tool_call(token, "inkorg_lista", {})
        data = resp.json()
        inkorg = data.get("result", {}).get("content", [{}])[0].get("text", "[]")
        items = json.loads(inkorg) if isinstance(inkorg, str) else inkorg

        for item in items:
            handling_id = item.get("id")
            if not handling_id:
                continue

            # Get handling details
            resp = await mcp_tool_call(token, "handling_hamta", {"id": handling_id})
            data = resp.json()
            content = data.get("result", {}).get("content", [{}])[0].get("text", "{}")
            handling = json.loads(content) if isinstance(content, str) else content

            # Ask LLM to classify
            prompt = f"""Klassa denna handling:
{json.dumps(handling, ensure_ascii=False, default=str)}

Return JSON with: avsikt, allman_status, process_kod, riktning, datum, avsandare, mottagare, beskrivning, sekretess_lagrum, sekretess_falt, larm"""

            try:
                klassa_result = llm_func(prompt)
            except Exception as e:
                print(f"LLM error for handling {handling_id}: {e}")
                # Notify admin
                try:
                    await mcp_tool_call(token, "notifiera", {
                        "roll": "ADMIN",
                        "handling_id": handling_id,
                        "skal": "klassning_misslyckades"
                    })
                except Exception:
                    pass
                continue

            # Call handling_klassa
            try:
                resp = await mcp_tool_call(token, "handling_klassa", {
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
                    "sekretess_falt": klassa_result.get("sekretess_falt", [])
                })
                data = resp.json()
                if resp.status_code != 200:
                    raise ValueError(data.get("error", "unknown"))
            except ValueError as e:
                # Retry once with error message
                print(f"Server error, retrying: {e}")
                try:
                    retry_prompt = prompt + f"\n\nServer error: {e}. Correct and retry."
                    klassa_result = llm_func(retry_prompt)
                    resp = await mcp_tool_call(token, "handling_klassa", {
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
                        "sekretess_falt": klassa_result.get("sekretess_falt", [])
                    })
                except Exception as e2:
                    print(f"Retry failed: {e2}")
                    try:
                        await mcp_tool_call(token, "notifiera", {
                            "roll": "ADMIN",
                            "handling_id": handling_id,
                            "skal": "klassning_misslyckades"
                        })
                    except Exception:
                        pass
                    continue

            # Check for larm
            larm = klassa_result.get("larm")
            if larm:
                try:
                    await mcp_tool_call(token, "notifiera", {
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
                    await mcp_tool_call(token, "begaran_skapa", {
                        "kalla_handling_id": handling_id,
                        "text": klassa_result.get("beskrivning", ""),
                        "kanal": "AUTO",
                        "typ": typ
                    })
                except Exception as e:
                    print(f"begaran_skapa error: {e}")

            print(f"Classified handling {handling_id}")

    except Exception as e:
        print(f"process_inkorg error: {e}")


async def main():
    """Main agent loop."""
    token = get_mcp_token()
    if not token:
        print("DIARIUM_MCP_TOKEN not set")
        return

    interval = int(os.environ.get("AGENT_INTERVAL", "60"))

    while True:
        try:
            await process_inkorg(token)
        except Exception as e:
            print(f"Agent loop error: {e}")
        time.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())
