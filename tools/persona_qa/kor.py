"""Autonom persona-testare för Autodiarium med Gemini Computer Use + lokal Playwright.

Körs med egna Gemini API-krediter (noll Antigravity-kvot):
    tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --dry-run
    tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --personas public,personal,bo
    tools/persona_qa/.venv/bin/python tools/persona_qa/kor.py --model gemini-4-neon --url https://alien.1-up.se

Standard:
- Startar en tillfällig lokal DIARIUM_DEMO=1-server med nysådd databas (skräpar aldrig ner live-demon)
  och en färdig Porten-session för Personalingången.
- Använder gemini-4-hydrogen (halva priset mot gemini-4-neon, $1.50/$7.50 per 1M tokens) med hård
  kostnadsspärr (--max-usd) och steggräns (--max-steps).
- Sparar kompakt Markdown-rapport + skärmbilder vid fynd i tmp/persona_qa/<tid>/.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from browser import BrowserSession  # noqa: E402
from personas import PERSONA_BY_ID, PERSONAS, Persona, bygg_uppdrag_prompt  # noqa: E402

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_ENV_FILE = os.path.expanduser("~/.config/autodiarium/gemini.env")

# Priser i USD per 1M tokens (input, output, implicit cache) enligt ai.google.dev.
MODEL_RATES: Dict[str, Tuple[float, float, float]] = {
    "gemini-4-hydrogen": (1.50, 7.50, 0.075),
    "gemini-4-neon": (3.00, 15.00, 0.15),
    "gemini-4-carbon": (5.00, 25.00, 0.25),
    "gemini-3.8-flash": (0.50, 3.00, 0.05),
}

SYSTEM_INSTRUCTION = (
    "Du är en noggrann QA-testare för ett svenskt skoldiarium (Autodiarium). "
    "Du styr webbläsaren steg för steg med computer_use, håller dig strikt inom måldomänen "
    "och rapporterar konkreta, reproducerbara buggar på tydlig svenska."
)


@dataclass
class SpendTracker:
    model: str
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    thought_tokens: int = 0

    def add_usage(self, usage: Any) -> None:
        if not usage:
            return
        self.input_tokens += int(getattr(usage, "total_input_tokens", 0) or 0)
        self.cached_tokens += int(getattr(usage, "total_cached_tokens", 0) or 0)
        self.output_tokens += int(getattr(usage, "total_output_tokens", 0) or 0)
        self.thought_tokens += int(getattr(usage, "total_thought_tokens", 0) or 0)

    @property
    def usd(self) -> float:
        in_r, out_r, cache_r = MODEL_RATES.get(self.model, (3.00, 15.00, 0.15))
        billable_in = max(0, self.input_tokens - self.cached_tokens)
        return (
            billable_in * in_r
            + self.cached_tokens * cache_r
            + (self.output_tokens + self.thought_tokens) * out_r
        ) / 1_000_000.0


def load_api_key(env_file: Optional[str]) -> Optional[str]:
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    candidates = [env_file] if env_file else [DEFAULT_ENV_FILE, os.path.join(REPO_ROOT, ".env.persona_qa")]
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, _, v = s.partition("=")
                k = k.strip().removeprefix("export ").strip()
                v = v.strip().strip('"').strip("'")
                if k in ("GEMINI_API_KEY", "GOOGLE_API_KEY") and v:
                    os.environ[k] = v
                    return v
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def local_demo_server() -> Iterator[Tuple[str, str]]:
    """Startar en tillfällig DIARIUM_DEMO=1-instans med nysådd DB och en färdig Porten-session."""
    tmp = tempfile.mkdtemp(prefix="autodiarium_qa_")
    db_path = os.path.join(tmp, "d.db")
    files_dir = os.path.join(tmp, "filer")
    os.makedirs(files_dir, exist_ok=True)
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    env["DIARIUM_DB"] = db_path
    env["DIARIUM_FILES"] = files_dir
    env["DIARIUM_DEMO"] = "1"
    env.setdefault("DIARIUM_LLM_URL", "http://127.0.0.1:8080/v1")

    app_py = os.path.join(REPO_ROOT, ".venv", "bin", "python")
    app_uvicorn = os.path.join(REPO_ROOT, ".venv", "bin", "uvicorn")

    seed_code = (
        "import os, sys; sys.path.insert(0, 'src'); sys.path.insert(0, 'tests'); "
        "from diarium import db as ddb, porten as pt; import seed_demo; "
        f"seed_demo.seed({tmp!r}); "
        "c = ddb.connect(os.environ['DIARIUM_DB']); "
        "c.execute(\"INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lamna_in', '1')\"); "
        "c.execute(\"INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')\"); "
        "c.commit(); "
        "fel, kod = pt.skicka_lank(c, 'anna.larare@exempel.se', '127.0.0.1', val='', mejla=False); "
        "assert not fel, fel; sess, _ = pt.oppna(c, kod); c.close(); print(sess)"
    )
    sess = subprocess.check_output([app_py, "-c", seed_code], cwd=REPO_ROOT, env=env, text=True).strip().splitlines()[-1]

    srv = subprocess.Popen(
        [app_uvicorn, "diarium.api:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        ready = False
        for _ in range(60):
            try:
                if urllib.request.urlopen(f"{base_url}/halsa", timeout=1).status == 200:
                    ready = True
                    break
            except Exception:
                time.sleep(0.15)
        if not ready:
            err = (srv.stderr.read() or b"").decode("utf-8", errors="replace") if srv.stderr else ""
            raise RuntimeError(f"Lokal demoserver svarade inte på {base_url}/halsa:\n{err[:600]}")
        yield base_url, sess
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except subprocess.TimeoutExpired:
            srv.kill()
        shutil.rmtree(tmp, ignore_errors=True)


def computer_use_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "computer_use",
            "environment": "browser",
            "enable_prompt_injection_detection": True,
            "disabled_safety_policies": ["data_modification", "sensitive_data_modification"],
        }
    ]


def build_initial_request(
    model: str,
    prompt_text: str,
    screenshot_b64: str,
    thinking_level: str,
) -> Dict[str, Any]:
    return {
        "model": model,
        "system_instruction": SYSTEM_INSTRUCTION,
        "input": [
            {"type": "text", "text": prompt_text},
            {"type": "image", "mime_type": "image/png", "data": screenshot_b64},
        ],
        "tools": computer_use_tools(),
        "generation_config": {"thinking_level": thinking_level},
    }


def build_followup_request(
    model: str,
    previous_interaction_id: str,
    function_results: List[Dict[str, Any]],
    thinking_level: str,
) -> Dict[str, Any]:
    return {
        "model": model,
        "previous_interaction_id": previous_interaction_id,
        "input": function_results,
        "tools": computer_use_tools(),
        "generation_config": {"thinking_level": thinking_level},
    }


def extract_function_calls(interaction: Any) -> List[Any]:
    steps = getattr(interaction, "steps", None) or []
    return [s for s in steps if getattr(s, "type", None) == "function_call"]


def run_persona(
    persona: Persona,
    base_url: str,
    porten_cookie: Optional[str],
    out_dir: str,
    client: Any,
    model: str,
    thinking_level: str,
    max_steps: int,
    max_usd: float,
    spend: SpendTracker,
    width: int,
    height: int,
    headless: bool,
    save_all_screenshots: bool,
    dry_run: bool,
) -> Dict[str, Any]:
    shot_dir = os.path.join(out_dir, persona.id)
    started = time.time()
    actions_log: List[Dict[str, Any]] = []
    report_md = ""
    stop_reason = "completed"

    if persona.kraver_porten and not porten_cookie:
        return {
            "persona": persona.id,
            "namn": persona.namn,
            "roll": persona.roll,
            "status": "skipped",
            "stop_reason": "Saknar Porten-kaka för live-URL (kör lokalt eller skicka --porten-cookie).",
            "steps": 0,
            "seconds": 0.0,
            "report_md": "Hoppades över: Personalingången kräver aktiv Porten-session (`--porten-cookie` mot live-URL).",
            "fel": {"console_errors": [], "page_errors": [], "http_5xx": [], "http_4xx": [], "layout_issues": []},
            "screenshots": [],
        }

    with BrowserSession(
        base_url=base_url,
        width=width,
        height=height,
        headless=headless,
        screenshot_dir=shot_dir,
        save_all_screenshots=save_all_screenshots,
    ) as bs:
        if persona.kraver_porten and porten_cookie:
            bs.set_porten_cookie(porten_cookie)
        elif persona.demo_knapp:
            bs.demo_login(persona.demo_knapp)
        bs.goto(persona.start_path)
        bs.check_layout()
        init_b64 = bs.screenshot_b64("step_00_start", force_save=save_all_screenshots)

        prompt_text = bygg_uppdrag_prompt(persona, base_url, max_steps)
        req1 = build_initial_request(model, prompt_text, init_b64, thinking_level)

        if dry_run:
            # Validera payloaden skarpt mot google-genai:s egna Pydantic-modeller (0 API-anrop).
            from google.genai._gaos.types.interactions.createmodelinteraction import CreateModelInteraction

            CreateModelInteraction.model_validate(req1)
            fake_followup = build_followup_request(
                model,
                "dry_run_id",
                [
                    {
                        "type": "function_result",
                        "name": "click_at",
                        "call_id": "dry_call_1",
                        "result": [
                            {"type": "text", "text": json.dumps({"url": bs.page.url, "status": "ok"})},
                            {"type": "image", "mime_type": "image/png", "data": init_b64},
                        ],
                    }
                ],
                thinking_level,
            )
            CreateModelInteraction.model_validate(fake_followup)
            stop_reason = "dry_run_ok"
            report_md = f"Dry-run OK på `{bs.page.url}` (SDK-payload validerad, 0 API-anrop)."
        else:
            if spend.usd >= max_usd:
                stop_reason = "budget_cap"
                report_md = f"Stoppad före start: kostnadstaket (${max_usd:.2f}) nått."
            else:
                interaction = client.interactions.create(**req1)
                spend.add_usage(getattr(interaction, "usage", None))

                for step_nr in range(1, max_steps + 1):
                    calls = extract_function_calls(interaction)
                    if not calls:
                        report_md = (getattr(interaction, "output_text", None) or "").strip()
                        stop_reason = "completed"
                        break

                    if spend.usd >= max_usd:
                        stop_reason = "budget_cap"
                        report_md = (getattr(interaction, "output_text", None) or "").strip() or (
                            f"Avbruten vid steg {step_nr}: kostnadstaket (${max_usd:.2f}) nått."
                        )
                        break

                    fn_results: List[Dict[str, Any]] = []
                    for idx, call in enumerate(calls):
                        cname = getattr(call, "name", "")
                        cargs = dict(getattr(call, "arguments", None) or {})
                        cid = getattr(call, "id", f"call_{step_nr}_{idx}")
                        res = bs.execute_action(cname, cargs)
                        has_issue = bool(
                            res.get("status") != "ok"
                            or res.get("new_console_errors")
                            or res.get("new_page_errors")
                            or res.get("new_http_5xx")
                            or res.get("new_layout_issues")
                        )
                        shot_b64 = bs.screenshot_b64(f"step_{step_nr:02d}_{cname}", force_save=has_issue)
                        actions_log.append(
                            {
                                "step": step_nr,
                                "action": cname,
                                "intent": cargs.get("intent", ""),
                                "url": res.get("url", ""),
                                "status": res.get("status", "ok"),
                            }
                        )
                        fn_results.append(
                            {
                                "type": "function_result",
                                "name": cname,
                                "call_id": cid,
                                "result": [
                                    {"type": "text", "text": json.dumps(res, ensure_ascii=False)},
                                    {"type": "image", "mime_type": "image/png", "data": shot_b64},
                                ],
                            }
                        )

                    req_next = build_followup_request(model, interaction.id, fn_results, thinking_level)
                    interaction = client.interactions.create(**req_next)
                    spend.add_usage(getattr(interaction, "usage", None))
                else:
                    report_md = (getattr(interaction, "output_text", None) or "").strip()
                    stop_reason = "max_steps"
                    if not report_md and spend.usd < max_usd:
                        # Be om slutrapporten utan fler klick.
                        final_int = client.interactions.create(
                            model=model,
                            previous_interaction_id=interaction.id,
                            input=(
                                "Steggränsen är nådd. Gör inga fler klick. Skriv nu din koncisa "
                                "buggrapport i Markdown utifrån det du sett."
                            ),
                            generation_config={"thinking_level": thinking_level},
                        )
                        spend.add_usage(getattr(final_int, "usage", None))
                        report_md = (getattr(final_int, "output_text", None) or "").strip()

        hard_issues = bool(bs.fel.console_errors or bs.fel.page_errors or bs.fel.http_5xx or bs.fel.layout_issues)
        if hard_issues and not bs.sparade_skarmbilder:
            bs.screenshot_b64("final_issue", force_save=True)

        return {
            "persona": persona.id,
            "namn": persona.namn,
            "roll": persona.roll,
            "status": "issues" if hard_issues else "ok",
            "stop_reason": stop_reason,
            "steps": len(actions_log),
            "seconds": round(time.time() - started, 1),
            "actions": actions_log,
            "report_md": report_md,
            "fel": {
                "console_errors": bs.fel.console_errors,
                "page_errors": bs.fel.page_errors,
                "http_5xx": bs.fel.http_5xx,
                "http_4xx": bs.fel.http_4xx,
                "layout_issues": bs.fel.layout_issues,
            },
            "screenshots": bs.sparade_skarmbilder,
        }


def write_markdown_report(
    out_dir: str,
    base_url: str,
    model: str,
    spend: SpendTracker,
    results: List[Dict[str, Any]],
    dry_run: bool,
) -> str:
    lines = [
        f"# Autodiarium Persona-QA ({datetime.now().strftime('%Y-%m-%d %H:%M')})",
        "",
        f"- **Mål:** `{base_url}`",
        f"- **Modell:** `{model}`" + (" *(dry-run, 0 API-anrop)*" if dry_run else ""),
        f"- **Beräknad kostnad:** `${spend.usd:.4f}` "
        f"(in: {spend.input_tokens:,}, cache: {spend.cached_tokens:,}, "
        f"ut: {spend.output_tokens:,}, tanke: {spend.thought_tokens:,})",
        "",
        "| Persona | Roll | Steg | Tid | Status | Konsolfel | 5xx | Layout |",
        "|---|---|---:|---:|---|---:|---:|---:|",
    ]
    for r in results:
        f = r["fel"]
        c_err = len(f["console_errors"]) + len(f["page_errors"])
        lines.append(
            f"| {r['namn']} | `{r['roll']}` | {r['steps']} | {r['seconds']} s | "
            f"`{r['status']}` ({r['stop_reason']}) | {c_err} | {len(f['http_5xx'])} | {len(f['layout_issues'])} |"
        )
    lines.append("")

    for r in results:
        f = r["fel"]
        lines.append(f"## {r['namn']} (`{r['roll']}`)")
        if f["console_errors"] or f["page_errors"] or f["http_5xx"] or f["layout_issues"]:
            lines.append("### Automatiskt fångade fel (Playwright)")
            for e in f["console_errors"]:
                src_del = f" [resurs: `{e['src']}`]" if e.get("src") and e["src"] != e["url"] else ""
                lines.append(f"- **console.error** (`{e['url']}`{src_del}): `{e['text'][:300]}`")
            for e in f["page_errors"]:
                lines.append(f"- **pageerror** (`{e['url']}`): `{e['text'][:300]}`")
            for e in f["http_5xx"]:
                lines.append(f"- **HTTP {e['status']}**: `{e['url']}`")
            for e in f["layout_issues"]:
                lines.append(f"- **Layout** (`{e['url']}`): `{json.dumps(e, ensure_ascii=False)}`")
            lines.append("")
        if r["screenshots"]:
            lines.append("### Sparade skärmbilder")
            for s in r["screenshots"]:
                lines.append(f"- `{s}`")
            lines.append("")
        if r["report_md"]:
            lines.append("### Agentens rapport")
            lines.append(r["report_md"])
            lines.append("")

    path = os.path.join(out_dir, "rapport.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip() + "\n")
    with open(os.path.join(out_dir, "resultat.json"), "w", encoding="utf-8") as fh:
        json.dump(
            {
                "base_url": base_url,
                "model": model,
                "dry_run": dry_run,
                "usd": round(spend.usd, 5),
                "tokens": {
                    "input": spend.input_tokens,
                    "cached": spend.cached_tokens,
                    "output": spend.output_tokens,
                    "thought": spend.thought_tokens,
                },
                "results": results,
            },
            fh,
            ensure_ascii=False,
            indent=2,
        )
    return path


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Autonom persona-QA för Autodiarium med Gemini Computer Use.")
    ap.add_argument("--url", default="", help="Mål-URL (t.ex. https://alien.1-up.se). Tom = lokal nysådd demo-server.")
    ap.add_argument("--model", default="gemini-4-hydrogen", help="Gemini-modell (standard: gemini-4-hydrogen; t.ex. gemini-4-neon).")
    ap.add_argument("--thinking", default="low", choices=("minimal", "low", "medium", "high"), help="Tänkenivå (standard: low).")
    ap.add_argument("--personas", default="all", help="Kommaseparerade persona-id:n eller 'all': " + ",".join(PERSONA_BY_ID))
    ap.add_argument("--max-steps", type=int, default=20, help="Max antal steg per persona (standard: 20).")
    ap.add_argument("--max-usd", type=float, default=1.00, help="Hård kostnadsgräns i USD för hela körningen (standard: 1.00).")
    ap.add_argument("--porten-cookie", default="", help="Valfri lamna_in-kaka vid live --url för 'personal'-personan.")
    ap.add_argument("--mobile", action="store_true", help="Kör i mobilvy (390×844) istället för desktop (1280×800).")
    ap.add_argument("--headed", action="store_true", help="Visa webbläsarfönstret medan agenten klickar.")
    ap.add_argument("--save-all-screenshots", action="store_true", help="Spara skärmbild för varje steg (annars bara vid fynd).")
    ap.add_argument("--out", default="", help="Utkatalog (standard: tmp/persona_qa/<tid>).")
    ap.add_argument("--env-file", default="", help="Sökväg till lokal env-fil med GEMINI_API_KEY.")
    ap.add_argument("--dry-run", action="store_true", help="Testa server, inloggning, Playwright och SDK-validering utan API-anrop ($0).")
    return ap.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    if args.personas.strip().lower() == "all":
        selected = list(PERSONAS)
    else:
        ids = [x.strip().lower() for x in args.personas.split(",") if x.strip()]
        unknown = [x for x in ids if x not in PERSONA_BY_ID]
        if unknown:
            print(f"Okända personas: {', '.join(unknown)}. Tillgängliga: {', '.join(PERSONA_BY_ID)}", file=sys.stderr)
            return 2
        selected = [PERSONA_BY_ID[x] for x in ids]

    client = None
    if not args.dry_run:
        key = load_api_key(args.env_file or None)
        if not key:
            print(
                "Saknar GEMINI_API_KEY. Sätt miljövariabeln eller skapa "
                f"{DEFAULT_ENV_FILE} (chmod 600) med raden: GEMINI_API_KEY=din-nyckel",
                file=sys.stderr,
            )
            return 2
        from google import genai

        client = genai.Client(api_key=key)

    out_dir = os.path.abspath(
        args.out or os.path.join(REPO_ROOT, "tmp", "persona_qa", datetime.now().strftime("%Y-%m-%d_%H%M%S"))
    )
    os.makedirs(out_dir, exist_ok=True)
    width, height = (390, 844) if args.mobile else (1280, 800)
    spend = SpendTracker(model=args.model)

    @contextmanager
    def target_ctx() -> Iterator[Tuple[str, Optional[str]]]:
        if args.url:
            yield args.url.rstrip("/"), (args.porten_cookie or None)
        else:
            with local_demo_server() as pair:
                yield pair

    results: List[Dict[str, Any]] = []
    with target_ctx() as (base_url, porten_cookie):
        print(f"Persona-QA: {base_url} | modell={args.model} | personas={[p.id for p in selected]} | dry_run={args.dry_run}")
        for p in selected:
            r = run_persona(
                persona=p,
                base_url=base_url,
                porten_cookie=porten_cookie,
                out_dir=out_dir,
                client=client,
                model=args.model,
                thinking_level=args.thinking,
                max_steps=args.max_steps,
                max_usd=args.max_usd,
                spend=spend,
                width=width,
                height=height,
                headless=not args.headed,
                save_all_screenshots=args.save_all_screenshots,
                dry_run=args.dry_run,
            )
            results.append(r)
            f = r["fel"]
            print(
                f"  [{p.id:8s}] {r['status']:7s} ({r['stop_reason']}) | {r['steps']:2d} steg | {r['seconds']:4.1f} s | "
                f"console={len(f['console_errors'])+len(f['page_errors'])} 5xx={len(f['http_5xx'])} layout={len(f['layout_issues'])} | "
                f"totalt=${spend.usd:.4f}",
                flush=True,
            )
        report_path = write_markdown_report(out_dir, base_url, args.model, spend, results, args.dry_run)

    print(f"\nRapport skriven: {report_path}")
    return 1 if any(r["status"] == "issues" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
