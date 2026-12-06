"""Playwright-exekverare för Gemini Computer Use med hårda felfällor och ursprungsspärr."""
from __future__ import annotations

import base64
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Page, sync_playwright

# Mappning från Gemini Computer Use-tangentnamn till Playwright-tangentnamn.
_KEY_MAP = {
    "return": "Enter",
    "enter": "Enter",
    "esc": "Escape",
    "escape": "Escape",
    "backspace": "Backspace",
    "delete": "Delete",
    "tab": "Tab",
    "space": "Space",
    "control": "Control",
    "ctrl": "Control",
    "alt": "Alt",
    "shift": "Shift",
    "meta": "Meta",
    "command": "Meta",
    "cmd": "Meta",
    "super": "Meta",
    "up": "ArrowUp",
    "down": "ArrowDown",
    "left": "ArrowLeft",
    "right": "ArrowRight",
    "arrow_up": "ArrowUp",
    "arrow_down": "ArrowDown",
    "arrow_left": "ArrowLeft",
    "arrow_right": "ArrowRight",
    "page_up": "PageUp",
    "page_down": "PageDown",
    "home": "Home",
    "end": "End",
}


def map_key_combo(keys: Any) -> str:
    if isinstance(keys, (list, tuple)):
        delar = [str(k).strip() for k in keys if str(k).strip()]
    else:
        delar = [k.strip() for k in str(keys or "").replace(" ", "+").split("+") if k.strip()]
    return "+".join(_KEY_MAP.get(d.lower(), d) for d in delar)


def denormalize(val: Any, size: int) -> int:
    try:
        v = float(val)
    except (TypeError, ValueError):
        return 0
    return max(0, min(size - 1, round(v * size / 1000.0)))


def _extract_xy(args: Dict[str, Any], width: int, height: int) -> Optional[Tuple[int, int]]:
    if "x" in args and "y" in args and args["x"] is not None and args["y"] is not None:
        return denormalize(args["x"], width), denormalize(args["y"], height)
    coord = args.get("coordinate") or args.get("point")
    if isinstance(coord, (list, tuple)) and len(coord) >= 2:
        return denormalize(coord[0], width), denormalize(coord[1], height)
    return None


def same_origin(url: str, base_url: str) -> bool:
    u = urlparse(url)
    b = urlparse(base_url)
    if not u.scheme and not u.netloc:
        return True
    return u.scheme == b.scheme and u.netloc == b.netloc


@dataclass
class FelLogg:
    console_errors: List[Dict[str, str]] = field(default_factory=list)
    page_errors: List[Dict[str, str]] = field(default_factory=list)
    http_5xx: List[Dict[str, Any]] = field(default_factory=list)
    http_4xx: List[Dict[str, Any]] = field(default_factory=list)
    layout_issues: List[Dict[str, Any]] = field(default_factory=list)

    def snapshot_counts(self) -> Tuple[int, int, int, int, int]:
        return (
            len(self.console_errors),
            len(self.page_errors),
            len(self.http_5xx),
            len(self.http_4xx),
            len(self.layout_issues),
        )

    def new_since(self, before: Tuple[int, int, int, int, int]) -> Dict[str, List[Any]]:
        c, p, h5, h4, lo = before
        return {
            "console_errors": self.console_errors[c:],
            "page_errors": self.page_errors[p:],
            "http_5xx": self.http_5xx[h5:],
            "http_4xx": self.http_4xx[h4:],
            "layout_issues": self.layout_issues[lo:],
        }


class BrowserSession:
    """En isolerad Chromium-session per persona med automatisk felinsamling."""

    def __init__(
        self,
        base_url: str,
        width: int = 1280,
        height: int = 800,
        headless: bool = True,
        screenshot_dir: Optional[str] = None,
        save_all_screenshots: bool = False,
    ):
        self.base_url = base_url.rstrip("/")
        self.width = width
        self.height = height
        self.headless = headless
        self.screenshot_dir = screenshot_dir
        self.save_all_screenshots = save_all_screenshots
        self.fel = FelLogg()
        self.sparade_skarmbilder: List[str] = []
        self._pw = None
        self._browser = None
        self._ctx = None
        self.page: Optional[Page] = None

    def __enter__(self) -> "BrowserSession":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        self._ctx = self._browser.new_context(
            viewport={"width": self.width, "height": self.height},
            locale="sv-SE",
        )
        self.page = self._ctx.new_page()
        self.page.set_default_timeout(12000)

        self.page.on(
            "console",
            lambda m: self._on_console_error(m) if m.type == "error" else None,
        )
        self.page.on(
            "pageerror",
            lambda err: self.fel.page_errors.append({"url": self.page.url, "text": str(err)}),
        )
        self.page.on(
            "response",
            lambda resp: self._on_response(resp),
        )
        return self

    def __exit__(self, *_exc) -> None:
        try:
            if self._ctx:
                self._ctx.close()
        finally:
            try:
                if self._browser:
                    self._browser.close()
            finally:
                if self._pw:
                    self._pw.stop()

    def _on_console_error(self, msg) -> None:
        txt = msg.text or ""
        # 400/403-svar från avsiktliga validerings- och behörighetstester loggas i http_4xx, inte som JS-krasch.
        if "Failed to load resource: the server responded with a status of 400" in txt or (
            "Failed to load resource: the server responded with a status of 403" in txt
        ):
            return
        self.fel.console_errors.append(
            {"url": self.page.url, "src": (msg.location or {}).get("url", ""), "text": txt}
        )

    def _on_response(self, resp) -> None:
        status = resp.status
        url = resp.url
        if not same_origin(url, self.base_url):
            return
        if status >= 500:
            self.fel.http_5xx.append({"status": status, "url": url})
        elif 400 <= status < 500 and not url.endswith("/favicon.ico"):
            self.fel.http_4xx.append({"status": status, "url": url})

    def set_porten_cookie(self, sess_value: str) -> None:
        self._ctx.add_cookies([{"name": "lamna_in", "value": sess_value, "url": self.base_url}])

    def demo_login(self, demo_knapp: str) -> None:
        """Logga in via 1-klicksknappen på /inlogg (DIARIUM_DEMO=1)."""
        assert self.page is not None
        self.page.goto(f"{self.base_url}/inlogg", wait_until="networkidle")
        btn = self.page.locator("form[action='/inlogg/demo'] button", has_text=demo_knapp).first
        if btn.count() == 0:
            btn = self.page.get_by_role("button", name=demo_knapp).first
        btn.click()
        self.page.wait_for_load_state("networkidle")

    def goto(self, path_or_url: str) -> None:
        assert self.page is not None
        target = urljoin(self.base_url + "/", path_or_url.lstrip("/")) if not path_or_url.startswith("http") else path_or_url
        if not same_origin(target, self.base_url):
            raise ValueError(f"Blockerad extern navigering till {target} (bara {self.base_url} tillåts).")
        self.page.goto(target, wait_until="domcontentloaded")
        try:
            self.page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:
            pass

    def check_layout(self) -> List[Dict[str, Any]]:
        assert self.page is not None
        try:
            res = self.page.evaluate(
                """() => {
                    const issues = [];
                    const overflow = document.documentElement.scrollWidth - window.innerWidth;
                    if (overflow > 4) {
                        issues.push({kind: 'horizontal_overflow', px: overflow});
                    }
                    const broken = [];
                    for (const img of document.querySelectorAll('img')) {
                        const cs = getComputedStyle(img);
                        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                        if (img.complete && img.naturalWidth === 0) {
                            broken.push(img.getAttribute('src') || '(no src)');
                        }
                    }
                    if (broken.length) {
                        issues.push({kind: 'broken_images', srcs: broken.slice(0, 5)});
                    }
                    return issues;
                }"""
            )
        except Exception:
            return []
        url = self.page.url
        found = []
        for item in res or []:
            entry = {"url": url, **item}
            # Undvik att logga samma layoutproblem upprepade gånger på samma URL.
            if entry not in self.fel.layout_issues:
                self.fel.layout_issues.append(entry)
                found.append(entry)
        return found

    def screenshot_bytes(self, tag: str = "", force_save: bool = False) -> bytes:
        assert self.page is not None
        raw = self.page.screenshot(type="png")
        if self.screenshot_dir and (self.save_all_screenshots or force_save):
            os.makedirs(self.screenshot_dir, exist_ok=True)
            fname = os.path.join(self.screenshot_dir, f"{tag or 'step'}.png")
            with open(fname, "wb") as f:
                f.write(raw)
            self.sparade_skarmbilder.append(fname)
        return raw

    def screenshot_b64(self, tag: str = "", force_save: bool = False) -> str:
        return base64.b64encode(self.screenshot_bytes(tag=tag, force_save=force_save)).decode("ascii")

    def execute_action(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Utför ett Gemini Computer Use-anrop i Playwright och returnerar statusdict."""
        assert self.page is not None
        args = args or {}
        before = self.fel.snapshot_counts()
        status = "ok"
        error_msg = ""

        try:
            if name in ("open_web_browser", "screenshot"):
                pass
            elif name == "navigate":
                url = str(args.get("url") or "").strip()
                if not url:
                    raise ValueError("Saknar url")
                if not url.startswith(("http://", "https://")):
                    url = urljoin(self.base_url + "/", url.lstrip("/"))
                self.goto(url)
            elif name == "search":
                self.goto("/sok")
            elif name in ("click_at", "click", "left_click"):
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.click(pt[0], pt[1])
            elif name == "double_click":
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.dblclick(pt[0], pt[1])
            elif name == "triple_click":
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.click(pt[0], pt[1], click_count=3)
            elif name == "right_click":
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.click(pt[0], pt[1], button="right")
            elif name == "middle_click":
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.click(pt[0], pt[1], button="middle")
            elif name in ("hover_at", "hover", "mouse_move"):
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.move(pt[0], pt[1])
            elif name in ("mouse_down", "press_mouse_button"):
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.move(pt[0], pt[1])
                self.page.mouse.down(button=str(args.get("button") or "left"))
            elif name in ("mouse_up", "release_mouse_button"):
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.move(pt[0], pt[1])
                self.page.mouse.up(button=str(args.get("button") or "left"))
            elif name in ("type_text_at", "type_text", "type"):
                pt = _extract_xy(args, self.width, self.height)
                text = str(args.get("text") or "")
                press_enter = bool(args.get("press_enter", name == "type_text_at"))
                clear_before = bool(args.get("clear_before_typing", name == "type_text_at"))
                if pt:
                    self.page.mouse.click(pt[0], pt[1])
                if clear_before:
                    self.page.keyboard.press("Control+A")
                    self.page.keyboard.press("Backspace")
                if text:
                    self.page.keyboard.type(text, delay=15)
                if press_enter:
                    self.page.keyboard.press("Enter")
            elif name in ("key_combination", "press_key", "shortcut", "press_key_combination"):
                combo = map_key_combo(args.get("keys") or args.get("key") or "")
                if combo:
                    self.page.keyboard.press(combo)
            elif name == "key_down":
                combo = map_key_combo(args.get("key") or args.get("keys") or "")
                if combo:
                    self.page.keyboard.down(combo)
            elif name in ("key_up", "release_key"):
                combo = map_key_combo(args.get("key") or args.get("keys") or "")
                if combo:
                    self.page.keyboard.up(combo)
            elif name in ("scroll", "scroll_document", "scroll_at"):
                pt = _extract_xy(args, self.width, self.height)
                if pt:
                    self.page.mouse.move(pt[0], pt[1])
                if "delta_x" in args or "delta_y" in args:
                    dx = int(args.get("delta_x") or 0)
                    dy = int(args.get("delta_y") or 0)
                else:
                    direction = str(args.get("direction") or "down").lower()
                    mag = int(
                        args.get("magnitude_in_pixels")
                        or args.get("magnitude")
                        or args.get("amount")
                        or (int(args.get("clicks") or 5) * 100)
                    )
                    dx, dy = {"down": (0, mag), "up": (0, -mag), "right": (mag, 0), "left": (-mag, 0)}.get(
                        direction, (0, mag)
                    )
                self.page.mouse.wheel(dx, dy)
            elif name in ("drag_and_drop", "drag"):
                path = args.get("path")
                if isinstance(path, list) and len(path) >= 2:
                    sx, sy = denormalize(path[0][0], self.width), denormalize(path[0][1], self.height)
                    dx, dy = denormalize(path[-1][0], self.width), denormalize(path[-1][1], self.height)
                else:
                    sx = denormalize(args.get("start_x", args.get("x")), self.width)
                    sy = denormalize(args.get("start_y", args.get("y")), self.height)
                    dx = denormalize(args.get("end_x", args.get("destination_x")), self.width)
                    dy = denormalize(args.get("end_y", args.get("destination_y")), self.height)
                self.page.mouse.move(sx, sy)
                self.page.mouse.down()
                self.page.mouse.move(dx, dy, steps=8)
                self.page.mouse.up()
            elif name in ("go_back", "back"):
                self.page.go_back(wait_until="domcontentloaded")
            elif name in ("go_forward", "forward"):
                self.page.go_forward(wait_until="domcontentloaded")
            elif name in ("wait_5_seconds", "wait", "pause"):
                secs = min(5.0, max(0.5, float(args.get("seconds") or args.get("duration") or 2.0)))
                time.sleep(secs)
            else:
                status = "unsupported_action"
                error_msg = f"Okänd åtgärd: {name}"
        except Exception as e:  # noqa: BLE001
            status = "error"
            error_msg = f"{type(e).__name__}: {e}"

        # Låt HTMX/navigering hinna landa efter klick/inmatning.
        time.sleep(0.45)
        try:
            self.page.wait_for_load_state("networkidle", timeout=2500)
        except Exception:
            pass

        # Förhindra att ett klick på en extern länk tar agenten utanför måldomänen.
        if not same_origin(self.page.url, self.base_url):
            bad_url = self.page.url
            self.page.goto(self.base_url, wait_until="domcontentloaded")
            status = "blocked_external_navigation"
            error_msg = f"Blockerade navigering utanför {self.base_url} ({bad_url})."

        self.check_layout()
        nya = self.fel.new_since(before)
        out: Dict[str, Any] = {"url": self.page.url, "status": status}
        if error_msg:
            out["error"] = error_msg
        if args.get("safety_decision"):
            out["safety_acknowledgement"] = True
        if nya["console_errors"]:
            out["new_console_errors"] = [e["text"][:200] for e in nya["console_errors"][:3]]
        if nya["page_errors"]:
            out["new_page_errors"] = [e["text"][:200] for e in nya["page_errors"][:3]]
        if nya["http_5xx"]:
            out["new_http_5xx"] = nya["http_5xx"][:3]
        if nya["layout_issues"]:
            out["new_layout_issues"] = nya["layout_issues"][:3]
        return out
