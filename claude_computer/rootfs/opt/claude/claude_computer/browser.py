"""The browser toolset: Claude works on web pages in the desktop's Chromium through the DevTools protocol."""

from __future__ import annotations

import asyncio
import base64
import io
import ipaddress
import logging
import os
import pwd
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import urlsplit

from anthropic.tools import ToolError
from anthropic.tools.browser import (
    BetaAsyncAbstractBrowserToolset20260801,
    BetaBrowserNavigateResult,
    BetaBrowserState,
    BetaDialogDismissed,
    BetaScreenshotResult,
    BetaToolsetCallContext,
    TabMissingError,
)
from PIL import Image
from playwright.async_api import Browser, BrowserContext, Download, Page, Playwright, async_playwright
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

log = logging.getLogger("claude.browser")

PAGE_SCRIPT = (Path(__file__).parent / "page_script.js").read_text()
HIT_SCRIPT = """(refs) => {
  const out = {};
  for (const ref of refs) {
    const el = window.__cc && window.__cc.element(ref);
    if (!el) { out[ref] = false; continue; }
    if (el.ownerDocument !== document) { out[ref] = null; continue; }
    const b = el.getBoundingClientRect();
    if (!b.width || !b.height) { out[ref] = false; continue; }
    if (b.bottom <= 0 || b.right <= 0 || b.top >= innerHeight || b.left >= innerWidth) { out[ref] = null; continue; }
    const x = Math.min(Math.max(b.left + b.width / 2, 0), innerWidth - 1);
    const y = Math.min(Math.max(b.top + b.height / 2, 0), innerHeight - 1);
    const hit = document.elementFromPoint(x, y);
    const label = hit && hit.closest ? hit.closest("label") : null;
    out[ref] = !!hit && (hit === el || el.contains(hit) || (label !== null && label.control === el));
  }
  return out;
}"""
TEXT_LIMIT = 40_000
TREE_LIMIT = 50_000

PW_KEYS = {
    "enter": "Enter",
    "return": "Enter",
    "kp_enter": "Enter",
    "esc": "Escape",
    "escape": "Escape",
    "backspace": "Backspace",
    "back_space": "Backspace",
    "del": "Delete",
    "delete": "Delete",
    "tab": "Tab",
    "space": "Space",
    "spacebar": "Space",
    "home": "Home",
    "end": "End",
    "insert": "Insert",
    "pageup": "PageUp",
    "page_up": "PageUp",
    "prior": "PageUp",
    "pagedown": "PageDown",
    "page_down": "PageDown",
    "next": "PageDown",
    "up": "ArrowUp",
    "down": "ArrowDown",
    "left": "ArrowLeft",
    "right": "ArrowRight",
    "arrowup": "ArrowUp",
    "arrowdown": "ArrowDown",
    "arrowleft": "ArrowLeft",
    "arrowright": "ArrowRight",
    "ctrl": "Control",
    "control": "Control",
    "alt": "Alt",
    "option": "Alt",
    "shift": "Shift",
    "cmd": "Meta",
    "command": "Meta",
    "meta": "Meta",
    "super": "Meta",
    "win": "Meta",
    "windows": "Meta",
    "capslock": "CapsLock",
    "caps_lock": "CapsLock",
    "plus": "+",
    "minus": "-",
}
PW_MODIFIERS = {"Control", "Alt", "Shift", "Meta"}
LOCAL_SUFFIXES = (".local", ".lan", ".home", ".internal", ".localdomain", ".fritz.box", ".home.arpa", ".localhost")
LOCAL_NAMES = {"localhost", "homeassistant", "supervisor", "hassio", "fritz.box"}


def pw_key(name: str) -> str:
    stripped = name.strip()
    if not stripped:
        raise ToolError("Empty key name.")
    alias = PW_KEYS.get(stripped.lower())
    if alias:
        return alias
    if re.fullmatch(r"[fF]\d{1,2}", stripped):
        return stripped.upper()
    return stripped


def pw_chord(text: str) -> str:
    if text.strip() == "+":
        return "+"
    parts = [part for part in text.strip().split("+") if part != ""]
    if not parts:
        raise ToolError("Empty key chord.")
    return "+".join(pw_key(part) for part in parts)


def pw_modifiers(text: str | None) -> list[str]:
    if not text:
        return []
    keys = []
    for part in text.replace(" ", "").split("+"):
        if not part:
            continue
        key = pw_key(part)
        if key not in PW_MODIFIERS:
            raise ToolError(f"'{part}' is not a modifier key (use shift, ctrl, alt or cmd).")
        keys.append(key)
    return keys


def is_local_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in LOCAL_NAMES or host.endswith(LOCAL_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return "." not in host  # single-label names resolve inside the local network
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )


def make_url_policy(allow_local: Callable[[], bool]) -> Callable[[Any, str], None]:
    def policy(_context: Any, url: str) -> None:
        if re.search(r"[\s\x00-\x1f\x7f]", url):
            raise ToolError("blocked: the address contains whitespace or a control character")
        with_scheme = url if re.match(r"[a-z][a-z0-9+.-]*:", url, re.I) else f"https://{url}"
        try:
            parts = urlsplit(with_scheme.replace("\\", "/"))
        except ValueError:
            raise ToolError("blocked: the address could not be parsed") from None
        if parts.scheme.lower() not in ("http", "https"):
            raise ToolError("blocked: only http and https addresses can be opened")
        host = (parts.hostname or "").lower()
        if not host:
            raise ToolError("blocked: the address has no host")
        if not allow_local() and is_local_host(host):
            raise ToolError(
                "blocked: addresses in the local network are switched off in the app settings (allow_local_network)"
            )

    return policy


def _give_to_desktop_user(path: Path) -> None:
    """Downloads are saved by the app (root); hand them to the desktop user so its tools can use them."""
    if os.geteuid() != 0:
        return
    try:
        entry = pwd.getpwnam(os.environ.get("CC_BASH_USER", "claude") or "claude")
        os.chown(path, entry.pw_uid, entry.pw_gid)
    except (KeyError, OSError):
        pass


# -- compact helpers for remote control from a chat ------------------------------------------------
FIELD_ROLES = {"textbox", "searchbox", "combobox", "spinbutton", "checkbox", "radio", "switch", "listbox", "slider"}
TEXT_FIELD_ROLES = {"textbox", "searchbox", "combobox", "spinbutton"}


def _clip(text: Any, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _norm(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


def _words(query: str) -> list[str]:
    return [word for word in re.split(r"[^\wäöüß]+", query.lower()) if len(word) > 1]


def rank_elements(query: str, items: list[dict[str, Any]], roles: set[str] | None = None) -> list[tuple[float, dict[str, Any]]]:
    """Page elements scored against a short description, best first; ties keep the page order."""
    phrase = _norm(query)
    words = _words(query)
    ranked: list[tuple[float, dict[str, Any]]] = []
    for item in items:
        if roles is not None and item.get("role") not in roles:
            continue
        name = _norm(item.get("name"))
        hay = str(item.get("hay", ""))
        score = 0.0
        if phrase and name == phrase:
            score += 20
        elif phrase and name.startswith(phrase):
            score += 10
        elif phrase and phrase in name:
            score += 8
        elif phrase and phrase in hay:
            score += 6
        for word in words:
            if word in name:
                score += 3
            elif word in hay:
                score += 1.5
        if score > 0:
            score += (0.5 if item.get("interactive") else 0) + (0.25 if item.get("inView") else 0)
            ranked.append((score, item))
    ranked.sort(key=lambda pair: -pair[0])
    return ranked


def compact_line(item: dict[str, Any]) -> str:
    """`ref_12 link "Wetter"` plus short state, without long attributes such as link targets."""
    line = str(item.get("line", ""))
    extra = line.split("]", 1)[1] if "]" in line else ""
    extra = re.sub(r'\s*href="[^"]*"', "", extra)
    extra = re.sub(r"\boffscreen\b", "", extra).strip()
    text = f"{item.get('ref')} {item.get('role', '')}"
    name = _clip(item.get("name"), 50)
    if name:
        text += f' "{name}"'
    if extra:
        text += " " + _clip(extra, 60)
    if not item.get("inView"):
        text += " (außerhalb)"
    elif item.get("hit") is False:
        text += " (verdeckt)"
    return text


def pick_element(ranked: list[tuple[float, dict[str, Any]]], text: str) -> tuple[dict[str, Any] | None, str]:
    """The element a description means, or None and the choices when that is not clear."""
    ranked = [pair for pair in ranked if pair[1].get("interactive")] or ranked
    if not ranked:
        return None, f'Nichts gefunden für "{text}".'
    best_score, best = ranked[0]
    strong = best_score >= 8
    margin = 0.01 if strong else 2
    rivals = [
        item for score, item in ranked[1:]
        if score >= best_score - margin and _norm(item.get("name")) != _norm(best.get("name"))
    ]
    if rivals or best_score < 3:
        options = "\n".join(compact_line(item) for _score, item in ranked[:5])
        return None, f'"{text}" ist nicht eindeutig, nichts ausgeführt. Mit "ref" wählen:\n{options}'
    return best, ""


def _net_error(error: Exception) -> str:
    match = re.search(r"net::ERR_[A-Z_]+", str(error))
    return match.group(0) if match else "the page could not be loaded"


class PlaywrightBrowser(BetaAsyncAbstractBrowserToolset20260801):
    """Driver for `browser_toolset_20260801` on the Chromium that runs on the desktop."""

    def __init__(
        self,
        *,
        cdp_url: str,
        downloads_dir: Path,
        on_capture: Callable[[bytes], None] | None = None,
        **options: Any,
    ) -> None:
        super().__init__(**options)
        self.cdp_url = cdp_url
        self.downloads_dir = downloads_dir
        self.on_capture = on_capture
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._ids: dict[int, str] = {}
        self._pages: dict[str, Page] = {}
        self._active: Page | None = None
        self._tab_counter = 0
        self._ref_counter = 0
        self._download_counter = 0
        self._changes: list[Any] = []
        self._connect_lock = asyncio.Lock()
        self._direct = False
        self._download_names: dict[str, str] = {}
        self._download_session: Any = None

    # -- connection & tabs ---------------------------------------------------
    @property
    def connected(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    async def ensure(self) -> None:
        if self.connected:
            return
        async with self._connect_lock:
            if self.connected:
                return
            if self._pw is None:
                self._pw = await async_playwright().start()
            last_error: Exception | None = None
            for _attempt in range(10):
                try:
                    self._browser = await self._pw.chromium.connect_over_cdp(self.cdp_url, timeout=15_000)
                    break
                except Exception as exc:  # Chromium may still be starting
                    last_error = exc
                    await asyncio.sleep(1.5)
            else:
                log.warning("CDP connection failed: %s", last_error)
                raise ToolError("The browser is not reachable right now. Try again in a moment.")
            contexts = self._browser.contexts
            self._context = contexts[0] if contexts else await self._browser.new_context()
            self._ids.clear()
            self._pages.clear()
            self._context.on("page", self._on_new_page)
            for page in self._context.pages:
                self._register(page)
            visible = [page for page in self._context.pages if not page.is_closed()]
            self._active = visible[-1] if visible else None
            await self._direct_downloads()

    async def _direct_downloads(self) -> None:
        """Chromium speichert Downloads selbst direkt in den Download-Ordner.

        Chromium läuft als Benutzer claude, Playwright (root) lenkt Downloads aber in einen eigenen
        temporären Ordner, den nur root beschreiben darf. Dadurch scheiterten Downloads (4.12.2026).
        """
        self._direct = False
        try:
            self.downloads_dir.mkdir(parents=True, exist_ok=True)
            session = await self._browser.new_browser_cdp_session()
            session.on("Browser.downloadWillBegin", self._on_download_begin)
            session.on("Browser.downloadProgress", self._on_download_progress)
            await session.send(
                "Browser.setDownloadBehavior",
                {"behavior": "allow", "downloadPath": str(self.downloads_dir), "eventsEnabled": True},
            )
            self._download_session = session
            self._direct = True
        except Exception as exc:
            log.warning("Direkte Downloads nicht eingerichtet, nutze Playwright: %s", exc)

    def _on_download_begin(self, event: dict[str, Any]) -> None:
        self._download_names[str(event.get("guid"))] = str(event.get("suggestedFilename") or "download")

    def _on_download_progress(self, event: dict[str, Any]) -> None:
        state = event.get("state")
        if state not in ("completed", "canceled"):
            return
        guid = str(event.get("guid"))
        name = self._download_names.pop(guid, "download")
        if state == "canceled":
            self._changes.append({"type": "download_failed", "download_id": guid[:8], "url": "", "error": "abgebrochen"})
            return
        target = self.downloads_dir / name
        if not target.exists():
            # Chromium hängt bei gleichen Namen " (1)" an: die neueste Datei nehmen
            files = [f for f in self.downloads_dir.iterdir() if f.is_file()]
            if files:
                target = max(files, key=lambda f: f.stat().st_mtime)
        size = target.stat().st_size if target.exists() else 0
        self._changes.append(
            {"type": "download_completed", "download_id": guid[:8], "url": "", "path": str(target), "size_bytes": size}
        )

    def _register(self, page: Page) -> str:
        key = id(page)
        if key in self._ids:
            return self._ids[key]
        self._tab_counter += 1
        tab_id = f"tab_{self._tab_counter}"
        self._ids[key] = tab_id
        self._pages[tab_id] = page
        page.on("dialog", lambda dialog: asyncio.ensure_future(self._on_dialog(dialog)))
        page.on("download", lambda download: asyncio.ensure_future(self._on_download(download)))
        page.on("close", lambda closed: self._on_close(closed))
        return tab_id

    def _on_new_page(self, page: Page) -> None:
        tab_id = self._register(page)
        self._active = page
        self._changes.append({"type": "tab_opened", "tab_id": tab_id})

    def _on_close(self, page: Page) -> None:
        tab_id = self._ids.pop(id(page), None)
        if tab_id:
            self._pages.pop(tab_id, None)
        if self._active is page:
            remaining = [p for p in self._pages.values() if not p.is_closed()]
            self._active = remaining[-1] if remaining else None

    async def _on_dialog(self, dialog: Any) -> None:
        try:
            if dialog.type == "beforeunload":
                await dialog.accept()
            else:
                await dialog.dismiss()
        except PlaywrightError:
            pass
        self._changes.append(BetaDialogDismissed(kind=str(dialog.type), message=str(dialog.message or "")[:300]))

    async def _on_download(self, download: Download) -> None:
        self._download_counter += 1
        download_id = f"download_{self._download_counter}"
        url = download.url
        self._changes.append({"type": "download_started", "download_id": download_id, "url": url})
        if self._direct:
            return  # Chromium speichert selbst, Abschluss kommt über _on_download_progress
        try:
            self.downloads_dir.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[/\\\x00-\x1f]", "_", download.suggested_filename or "download")[:180] or "download"
            target = self.downloads_dir / name
            stem, suffix = target.stem, target.suffix
            counter = 1
            while target.exists():
                counter += 1
                target = self.downloads_dir / f"{stem} ({counter}){suffix}"
            await download.save_as(target)
            _give_to_desktop_user(target)
            self._changes.append(
                {
                    "type": "download_completed",
                    "download_id": download_id,
                    "url": url,
                    "path": str(target),
                    "size_bytes": target.stat().st_size,
                }
            )
        except Exception:
            self._changes.append(
                {"type": "download_failed", "download_id": download_id, "url": url, "error": "The download failed."}
            )

    def _tab_id(self, page: Page) -> str:
        return self._ids.get(id(page)) or self._register(page)

    async def _page(self, tab_id: str | None, front: bool = True) -> Page:
        await self.ensure()
        if tab_id:
            page = self._pages.get(tab_id)
            if page is None or page.is_closed():
                raise TabMissingError()
        else:
            page = self._active if self._active and not self._active.is_closed() else None
            if page is None:
                pages = [p for p in self._pages.values() if not p.is_closed()]
                page = pages[-1] if pages else await self._context.new_page()  # type: ignore[union-attr]
        if front and page is not self._active:
            try:
                await page.bring_to_front()
            except PlaywrightError:
                pass
        self._active = page
        return page

    async def _entry(self, page: Page) -> dict[str, Any]:
        try:
            title = await asyncio.wait_for(page.title(), 2)
        except Exception:
            title = ""
        return {"tab_id": self._tab_id(page), "title": title, "url": page.url, "active": page is self._active}

    async def _browser_state(self, context: BetaToolsetCallContext) -> BetaBrowserState:
        tabs: list[dict[str, Any]] = []
        try:
            if self.connected:
                pages = [page for page in self._pages.values() if not page.is_closed()]
                if pages and (self._active is None or self._active.is_closed() or self._active not in pages):
                    self._active = pages[-1]
                for page in pages:
                    tabs.append(await self._entry(page))
        except Exception:
            log.exception("browser state failed")
            tabs = []
        changes, self._changes = self._changes, []
        open_ids = {tab["tab_id"] for tab in tabs}
        changes = [c for c in changes if not (isinstance(c, dict) and c.get("type") == "tab_opened" and c.get("tab_id") not in open_ids)]
        return BetaBrowserState(tabs=tabs, state_changes=changes)

    async def close(self) -> None:
        await super().close()
        try:
            if self._pw is not None:
                await self._pw.stop()
        except Exception:
            pass
        self._pw = None
        self._browser = None

    # -- page script helpers ---------------------------------------------------
    async def _script(self, page: Page, expression: str, arg: Any = None) -> Any:
        try:
            await page.evaluate(PAGE_SCRIPT)
            counter = await page.evaluate("(start) => window.__cc.init(start)", self._ref_counter)
            self._ref_counter = max(self._ref_counter, int(counter or 0))
            result = await page.evaluate(expression, arg)
            counter = await page.evaluate("() => window.__cc.init(0)")
            self._ref_counter = max(self._ref_counter, int(counter or 0))
            return result
        except PlaywrightError as exc:
            if "Execution context was destroyed" in str(exc) or "navigation" in str(exc).lower():
                raise ToolError("The page navigated while it was being read. Wait a moment and try again.") from None
            raise ToolError("The page could not be read.") from None

    async def _viewport(self, page: Page) -> tuple[int, int]:
        size = await page.evaluate("() => [window.innerWidth, window.innerHeight]")
        return int(size[0]), int(size[1])

    async def _point(self, page: Page, target: Any) -> tuple[int, int, str]:
        kind = getattr(target, "type", None)
        if kind == "coordinate":
            width, height = await self._viewport(page)
            x, y = int(target.x), int(target.y)
            if not (0 <= x < width and 0 <= y < height):
                raise ToolError(f"[{x}, {y}] is outside the {width}x{height} viewport.")
            return x, y, ""
        ref = getattr(target, "ref", "")
        info = await self._script(page, "(ref) => window.__cc.point(ref)", ref)
        if not info:
            raise ToolError(f"{ref} was not found. It may be stale after a navigation or re-render: call read_page or find again.")
        if info.get("error"):
            raise ToolError(f"{ref} is not visible on the page and cannot be targeted.")
        note = f" Note: another element ({info['covered']}) is on top at that point." if info.get("covered") else ""
        return int(info["x"]), int(info["y"]), note

    async def _settle(self, page: Page) -> None:
        await asyncio.sleep(0.3)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=4000)
        except Exception:
            pass

    async def _click(self, input: Any, button: str, count: int) -> str | None:
        page = await self._page(input.tab_id)
        x, y, note = await self._point(page, input.target)
        mods = pw_modifiers(getattr(input, "modifiers", None))
        for key in mods:
            await page.keyboard.down(key)
        try:
            await page.mouse.click(x, y, button=button, click_count=count, delay=40)  # type: ignore[arg-type]
        finally:
            for key in reversed(mods):
                await page.keyboard.up(key)
        await self._settle(page)
        return note.strip() or None

    # -- navigation & capture -------------------------------------------------------
    async def navigate(self, context: BetaToolsetCallContext, input: Any) -> BetaBrowserNavigateResult:
        page = await self._page(input.tab_id)
        url = input.url.strip()
        response = None
        try:
            if url == "back":
                response = await page.go_back(wait_until="domcontentloaded", timeout=30_000)
            elif url == "forward":
                response = await page.go_forward(wait_until="domcontentloaded", timeout=30_000)
            elif url == "reload":
                response = await page.reload(wait_until="domcontentloaded", timeout=30_000)
            else:
                if not re.match(r"[a-z][a-z0-9+.-]*:", url, re.I):
                    url = f"https://{url}"
                response = await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        except PlaywrightTimeout:
            response = None
        except PlaywrightError as exc:
            raise ToolError(f"Navigation failed: {_net_error(exc)}") from None
        try:
            await page.wait_for_load_state("load", timeout=4000)
        except Exception:
            pass
        try:
            title = await asyncio.wait_for(page.title(), 3)
        except Exception:
            title = ""
        return BetaBrowserNavigateResult(url=page.url, status=response.status if response else None, title=title)

    async def capture(self, page: Page | None = None) -> bytes:
        page = page or await self._page(None)
        return await page.screenshot(type="jpeg", quality=80, timeout=20_000)

    async def screenshot(self, context: BetaToolsetCallContext, input: Any) -> BetaScreenshotResult:
        page = await self._page(input.tab_id)
        try:
            data = await self.capture(page)
        except PlaywrightError:
            raise ToolError("The screenshot failed.") from None
        if self.on_capture:
            self.on_capture(data)
        return BetaScreenshotResult(data=base64.b64encode(data).decode(), media_type="image/jpeg")

    async def zoom(self, context: BetaToolsetCallContext, input: Any) -> BetaScreenshotResult:
        page = await self._page(input.tab_id)
        width, height = await self._viewport(page)
        region = list(input.region or [])
        if len(region) != 4:
            raise ToolError("region must be [x0, y0, x1, y1].")
        x0, y0, x1, y1 = (int(v) for v in region)
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ToolError(f"region must lie within the {width}x{height} viewport with x0<x1 and y0<y1.")
        try:
            raw = await page.screenshot(type="png", clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}, timeout=20_000)
        except PlaywrightError:
            raise ToolError("The zoom capture failed.") from None
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        scale = min(width / image.width, height / image.height)
        image = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, "PNG", optimize=True)
        return BetaScreenshotResult(data=base64.b64encode(buffer.getvalue()).decode(), media_type="image/png")

    # -- pointer -----------------------------------------------------------------
    async def left_click(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        return await self._click(input, "left", 1)

    async def right_click(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        return await self._click(input, "right", 1)

    async def middle_click(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        return await self._click(input, "middle", 1)

    async def double_click(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        return await self._click(input, "left", 2)

    async def triple_click(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        return await self._click(input, "left", 3)

    async def hover(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        x, y, note = await self._point(page, input.target)
        await page.mouse.move(x, y, steps=4)
        await asyncio.sleep(0.3)
        return note.strip() or None

    async def left_click_drag(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        sx, sy, _ = await self._point(page, input.from_)
        ex, ey, _ = await self._point(page, input.target)
        await page.mouse.move(sx, sy)
        await page.mouse.down()
        await page.mouse.move(ex, ey, steps=12)
        await page.mouse.up()
        await self._settle(page)
        return None

    async def left_mouse_down(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        x, y, _ = await self._point(page, input.target)
        await page.mouse.move(x, y)
        await page.mouse.down()
        return None

    async def left_mouse_up(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        x, y, _ = await self._point(page, input.target)
        await page.mouse.move(x, y)
        await page.mouse.up()
        await self._settle(page)
        return None

    async def mouse_move(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        x, y, _ = await self._point(page, input.target)
        await page.mouse.move(x, y, steps=4)
        return None

    async def scroll(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        x, y, _ = await self._point(page, input.target)
        amount = int(input.scroll_amount or 3)
        if not 1 <= amount <= 10:
            raise ToolError("scroll_amount must be between 1 and 10.")
        delta = amount * 100
        dx, dy = {"up": (0, -delta), "down": (0, delta), "left": (-delta, 0), "right": (delta, 0)}.get(
            str(input.scroll_direction), (0, 0)
        )
        if dx == dy == 0:
            raise ToolError("scroll_direction must be up, down, left or right.")
        await page.mouse.move(x, y)
        await page.mouse.wheel(dx, dy)
        await asyncio.sleep(0.4)
        return None

    async def scroll_to(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        ref = input.target.ref
        found = await self._script(page, "(ref) => window.__cc.scrollTo(ref)", ref)
        if not found:
            raise ToolError(f"{ref} was not found. It may be stale: call read_page or find again.")
        await asyncio.sleep(0.3)
        return None

    # -- keyboard --------------------------------------------------------------------
    async def type(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        text = input.text or ""
        await page.keyboard.type(text, delay=8 if len(text) < 200 else 0)
        await asyncio.sleep(0.2)
        return None

    async def key(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        repeat = int(input.repeat or 1)
        if not 1 <= repeat <= 100:
            raise ToolError("repeat must be between 1 and 100.")
        text = input.text
        chords = [pw_chord(part) for part in text.split(" ") if part.strip()] if text.strip() else ["Space"]
        for _ in range(repeat):
            for chord in chords:
                await page.keyboard.press(chord, delay=30)
        await self._settle(page)
        return None

    async def hold_key(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        duration = float(input.duration)
        if not 0 <= duration <= 30:
            raise ToolError("duration must be between 0 and 30 seconds.")
        keys = pw_chord(input.text).split("+") if input.text.strip() != "+" else ["+"]
        for key in keys:
            await page.keyboard.down(key)
        try:
            await asyncio.sleep(duration)
        finally:
            for key in reversed(keys):
                await page.keyboard.up(key)
        return None

    async def wait(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        duration = float(input.duration)
        if not 0 <= duration <= 30:
            raise ToolError("duration must be between 0 and 30 seconds.")
        await asyncio.sleep(duration)
        return None

    # -- reading ----------------------------------------------------------------------
    async def read_page(self, context: BetaToolsetCallContext, input: Any) -> str:
        page = await self._page(input.tab_id, front=False)
        options = {"filter": input.filter, "depth": input.depth or 15, "ref": input.ref}
        result = await self._script(page, "(opts) => window.__cc.tree(opts)", options)
        if result.get("error") == "stale":
            raise ToolError(f"{input.ref} was not found. It may be stale: call read_page without ref first.")
        text = result.get("text") or "(no visible elements)"
        out = f"{result.get('header', '')}\n{text}"
        if result.get("truncated"):
            out += "\n[Output cut at 50,000 characters: narrow it with a smaller depth or a ref.]"
        return out

    async def find(self, context: BetaToolsetCallContext, input: Any) -> str:
        page = await self._page(input.tab_id, front=False)
        query = (input.query or "").strip()
        if not query:
            raise ToolError("query must not be empty.")
        items = await self._script(page, "() => window.__cc.candidates()")
        words = [w for w in re.split(r"[^\wäöüß]+", query.lower()) if len(w) > 1]
        phrase = query.lower()
        scored = []
        for item in items or []:
            hay = item.get("hay", "")
            name = (item.get("name") or "").lower()
            role = item.get("role", "")
            score = 0.0
            if phrase and phrase in hay:
                score += 6
            for word in words:
                if word in name:
                    score += 3
                elif word in hay:
                    score += 1.5
                if word == role or (word in ("button", "knopf", "schaltfläche") and role == "button") or (
                    word in ("field", "feld", "input", "eingabe", "textbox") and role in ("textbox", "searchbox")
                ) or (word in ("link",) and role == "link"):
                    score += 1
            if score > 0 and item.get("interactive"):
                score += 0.5
            if score > 0 and item.get("inView"):
                score += 0.25
            if score > 0:
                scored.append((score, item))
        scored.sort(key=lambda pair: -pair[0])
        if not scored:
            return f'No elements matched "{query}". Try read_page, or describe the element differently.'
        lines = [item["line"] + ("" if item.get("inView") else "") for _score, item in scored[:20]]
        return f'Matches for "{query}" (best first):\n' + "\n".join(lines)

    async def get_page_text(self, context: BetaToolsetCallContext, input: Any) -> str:
        page = await self._page(input.tab_id, front=False)
        data = await self._script(page, "() => window.__cc.pageText()")
        text = data.get("text", "")
        cut = len(text) > TEXT_LIMIT
        text = text[:TEXT_LIMIT]
        out = f"{data.get('title', '')}\n{data.get('url', '')}\n\n{text}"
        if cut:
            out += "\n[Text cut at 40,000 characters.]"
        return out

    async def form_input(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        ref = input.target.ref
        result = await self._script(page, "([ref, value]) => window.__cc.setValue(ref, value)", [ref, input.value])
        error = result.get("error") if isinstance(result, dict) else "unknown"
        if error == "stale":
            raise ToolError(f"{ref} was not found. It may be stale: call read_page or find again.")
        if error == "disabled":
            raise ToolError(f"{ref} is disabled.")
        if error == "no_option":
            options = ", ".join(result.get("options", []))
            raise ToolError(f"No option of {ref} matches that value. Options: {options}")
        if error:
            raise ToolError(f"{ref} is not a form field that can be set directly. Click it and type instead.")
        await asyncio.sleep(0.2)
        return f"Value is now {result.get('value', '')}"

    async def file_upload(self, context: BetaToolsetCallContext, input: Any) -> str | None:
        page = await self._page(input.tab_id)
        paths = [str(path) for path in (input.paths or [])]
        if not paths:
            raise ToolError("Only files from the uploads folder can be attached here.")
        await self._script(page, "() => true")
        handle = await page.evaluate_handle("(ref) => window.__cc.element(ref)", input.target.ref)
        element = handle.as_element()
        if element is None:
            raise ToolError(f"{input.target.ref} was not found. It may be stale: call read_page or find again.")
        try:
            await element.set_input_files(paths, timeout=15_000)
        except PlaywrightError:
            raise ToolError(f"{input.target.ref} does not accept files.") from None
        await asyncio.sleep(0.3)
        return f"Attached {len(paths)} file(s)."

    # -- tabs -------------------------------------------------------------------------
    async def new_tab(self, context: BetaToolsetCallContext, input: Any) -> dict[str, Any]:
        await self.ensure()
        page = await self._context.new_page()  # type: ignore[union-attr]
        self._register(page)
        try:
            await page.bring_to_front()
        except PlaywrightError:
            pass
        self._active = page
        return await self._entry(page)

    async def list_tabs(self, context: BetaToolsetCallContext, input: Any) -> list[dict[str, Any]]:
        await self.ensure()
        return [await self._entry(page) for page in self._pages.values() if not page.is_closed()]

    async def switch_tab(self, context: BetaToolsetCallContext, input: Any) -> dict[str, Any]:
        page = await self._page(input.tab_id)
        return await self._entry(page)

    async def close_tab(self, context: BetaToolsetCallContext, input: Any) -> None:
        await self.ensure()
        page = self._pages.get(input.tab_id)
        if page is None or page.is_closed():
            raise TabMissingError()
        open_pages = [p for p in self._pages.values() if not p.is_closed()]
        if len(open_pages) <= 1:
            # Closing the last tab would quit the browser; leave an empty tab instead.
            await page.goto("about:blank")
            return None
        await page.close()
        self._on_close(page)
        if self._active is not None:
            try:
                await self._active.bring_to_front()
            except PlaywrightError:
                pass
        return None

    # -- compact remote helpers: short answers for Claude in a chat -----------------------------
    async def remote_tabs(self) -> str:
        """Alle Tabs mit Titel, Adresse und JS-Speicher, damit schwere Tabs auffallen (ohne etwas zu schließen)."""
        await self.ensure()
        pages = [p for p in self._pages.values() if not p.is_closed()]
        if not pages:
            return "Keine Tabs offen."

        async def heap(page: Page) -> int | None:
            session = None
            try:
                session = await self._context.new_cdp_session(page)
                usage = await asyncio.wait_for(session.send("Runtime.getHeapUsage"), 3)
                return int(usage.get("usedSize", 0) // (1024 * 1024))
            except Exception:
                return None
            finally:
                if session is not None:
                    try:
                        await session.detach()
                    except Exception:
                        pass

        lines = []
        for page in pages:
            mb = await heap(page)
            try:
                title = await asyncio.wait_for(page.title(), 2)
            except Exception:
                title = ""
            mark = " (aktiv)" if page is self._active else ""
            size = f"{mb} MB" if mb is not None else "? MB"
            lines.append(f"{self._tab_id(page)}{mark}: {size} | {_clip(title, 60)} | {_clip(page.url, 80)}")
        return "\n".join(lines)

    async def page_line(self) -> str:
        """`title | url` of the active tab, plus the tab count when several are open."""
        if not self.connected:
            return ""
        pages = [p for p in self._pages.values() if not p.is_closed()]
        page = self._active if self._active is not None and not self._active.is_closed() else (pages[-1] if pages else None)
        if page is None:
            return ""
        try:
            title = await asyncio.wait_for(page.title(), 2)
        except Exception:
            title = ""
        line = f"{_clip(title, 70)} | {_clip(page.url, 120)}"
        if len(pages) > 1:
            line += f" | {len(pages)} Tabs, aktiv {self._tab_id(page)}"
        return line

    def take_changes(self) -> list[Any]:
        """Dialogs, downloads and new tabs since the last report, for callers outside the toolset."""
        open_ids = {self._ids.get(id(p)) for p in self._pages.values() if not p.is_closed()}
        changes, self._changes = self._changes, []
        return [c for c in changes if not (isinstance(c, dict) and c.get("type") == "tab_opened" and c.get("tab_id") not in open_ids)]

    async def _candidates(self, page: Page) -> list[dict[str, Any]]:
        return list(await self._script(page, "() => window.__cc.candidates()") or [])

    async def _ranked(self, page: Page, text: str, roles: set[str] | None = None, top: int = 12) -> list[tuple[float, dict[str, Any]]]:
        """Ranked matches where elements that are really visible beat hidden menu copies of the same name."""
        ranked = rank_elements(text, await self._candidates(page), roles)
        head, tail = ranked[:top], ranked[top:]
        hits = await self._hits(page, [item for _score, item in head])
        adjusted = []
        for score, item in head:
            hit = hits.get(str(item.get("ref")))
            item["hit"] = hit
            adjusted.append((score + (1 if hit is True else -2 if hit is False else 0), item))
        adjusted.sort(key=lambda pair: -pair[0])
        return adjusted + tail

    async def _hits(self, page: Page, items: list[dict[str, Any]]) -> dict[str, bool | None]:
        """Per ref: True when a click on its centre reaches it, False when something else is on top or it is
        clipped away, None when that cannot be told (outside the view, inside a frame)."""
        refs = [str(item.get("ref")) for item in items if item.get("ref")]
        if not refs:
            return {}
        try:
            return dict(await page.evaluate(HIT_SCRIPT, refs) or {})
        except PlaywrightError:
            return {}

    async def _after_action(self, page: Page, before: str) -> None:
        await self._settle(page)
        if page.url != before:
            try:
                await page.wait_for_load_state("load", timeout=5000)
            except Exception:
                pass

    async def remote_find(self, text: str, limit: int = 5) -> str:
        text = text.strip()
        if not text:
            raise ToolError('"text" fehlt.')
        page = await self._page(None, front=False)
        ranked = await self._ranked(page, text)
        if not ranked:
            return f'Nichts gefunden für "{text}".'
        lines = [compact_line(item) for _score, item in ranked[:limit]]
        if len(ranked) > limit:
            lines.append(f"(+{len(ranked) - limit} weitere)")
        return "\n".join(lines)

    async def remote_elements(self, limit: int = 30) -> str:
        page = await self._page(None, front=False)
        items = [i for i in await self._candidates(page) if i.get("interactive") and i.get("inView")]
        if not items:
            return "Keine bedienbaren Elemente im sichtbaren Bereich."
        hits = await self._hits(page, items[:400])
        shown, hidden = [], 0
        for item in items:
            item["hit"] = hits.get(str(item.get("ref")))
            if item["hit"] is False and item.get("role") not in FIELD_ROLES:
                hidden += 1  # copies in closed menus and the like
                continue
            shown.append(item)
        lines = [compact_line(item) for item in shown[:limit]]
        if len(shown) > limit:
            lines.append(f"(+{len(shown) - limit} weitere)")
        if hidden:
            lines.append(f"({hidden} verdeckte ausgelassen)")
        return "\n".join(lines)

    async def remote_click(self, text: str = "", ref: str = "") -> str:
        page = await self._page(None)
        if ref:
            label = str(await self._script(page, "(ref) => window.__cc.describe(ref)", ref) or ref)
        else:
            if not text.strip():
                raise ToolError('"text" oder "ref" angeben.')
            item, problem = pick_element(await self._ranked(page, text.strip()), text.strip())
            if item is None:
                raise ToolError(problem)
            ref = str(item["ref"])
            label = f"{item.get('role', '')} \"{_clip(item.get('name'), 50)}\""
        x, y, note = await self._point(page, SimpleNamespace(type="ref", ref=ref))
        before = page.url
        await page.mouse.click(x, y, delay=40)
        await self._after_action(page, before)
        return f"Geklickt: {label}{note}"

    async def remote_fill(self, field: str = "", ref: str = "", value: Any = "", submit: bool = False) -> str:
        page = await self._page(None)
        if ref:
            label = str(await self._script(page, "(ref) => window.__cc.describe(ref)", ref) or ref)
        else:
            if field.strip():
                item, problem = pick_element(await self._ranked(page, field.strip(), FIELD_ROLES), field.strip())
                if item is None:
                    raise ToolError(problem)
            else:
                items = await self._candidates(page)
                visible = [i for i in items if i.get("role") in TEXT_FIELD_ROLES and i.get("inView")]
                if not visible:
                    raise ToolError('Kein sichtbares Eingabefeld. Mit "field" oder "ref" angeben.')
                item = visible[0]
            ref = str(item["ref"])
            label = f"{item.get('role', '')} \"{_clip(item.get('name'), 50)}\""
        kind = await self._script(
            page,
            "(ref) => { const el = window.__cc.element(ref); if (!el) return null; return { tag: el.tagName, "
            "type: (el.getAttribute('type') || '').toLowerCase(), role: el.getAttribute('role') || '' }; }",
            ref,
        )
        if not kind:
            raise ToolError(f"{ref} wurde nicht gefunden. Die Seite hat sich wohl geändert: neu suchen.")
        secret = kind.get("type") == "password"
        if kind.get("tag") == "SELECT" or kind.get("type") in ("checkbox", "radio") or kind.get("role") in ("checkbox", "switch"):
            result = await self._script(page, "([ref, value]) => window.__cc.setValue(ref, value)", [ref, value])
            error = result.get("error") if isinstance(result, dict) else "unknown"
            if error == "no_option":
                raise ToolError("Keine passende Auswahl. Möglich: " + ", ".join(result.get("options", [])))
            if error:
                raise ToolError(f"{label} lässt sich nicht direkt setzen. Anklicken und tippen.")
            shown = _clip(result.get("value", value), 60)
        else:
            x, y, _note = await self._point(page, SimpleNamespace(type="ref", ref=ref))
            await page.mouse.click(x, y, delay=30)
            await page.keyboard.press("Control+a")
            text = str(value)
            if text:
                await page.keyboard.type(text, delay=6 if len(text) < 200 else 0)
            else:
                await page.keyboard.press("Backspace")
            shown = "••••" if secret else _clip(text, 60)
        out = f'Ausgefüllt: {label} = "{shown}"'
        if submit:
            before = page.url
            await page.keyboard.press("Enter")
            await self._after_action(page, before)
            out += ", Enter gedrückt"
        return out

    async def remote_read(self, max_chars: Any = 2000, start: Any = 0, query: str = "") -> str:
        page = await self._page(None, front=False)
        data = await self._script(page, "() => window.__cc.pageText()")
        text = re.sub(r"\n\s*\n+", "\n", str(data.get("text", "")))
        head = f"{_clip(data.get('title'), 70)} | {_clip(data.get('url'), 120)}"
        try:
            limit = min(max(int(max_chars), 200), 12_000)
        except (TypeError, ValueError):
            limit = 2000
        if query.strip():
            words = _words(query) or [query.strip().lower()]
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            hits = [sum(1 for word in words if word in line.lower()) for line in lines]
            best = max(hits, default=0)
            if best == 0:
                return f'{head}\nNichts gefunden für "{query}" ({len(text)} Zeichen Text).'
            need = max(1, min(best, (len(words) + 1) // 2))
            keep: set[int] = set()
            for index, count in enumerate(hits):
                if count >= need:
                    keep.update((index - 1, index, index + 1))
            out: list[str] = []
            size, last = 0, None
            for index in sorted(i for i in keep if 0 <= i < len(lines)):
                line = _clip(lines[index], 300)
                if size + len(line) > limit:
                    out.append("[gekürzt]")
                    break
                if last is not None and index != last + 1:
                    out.append("…")
                out.append(line)
                size += len(line) + 1
                last = index
            return head + "\n" + "\n".join(out)
        try:
            first = max(0, int(start))
        except (TypeError, ValueError):
            first = 0
        chunk = text[first : first + limit]
        end = first + len(chunk)
        info = f"Zeichen {first}–{end} von {len(text)}"
        if end < len(text):
            info += f', weiter mit "from": {end}'
        return f"{head}\n{chunk}\n[{info}]"

    async def remote_scroll(self, direction: str = "down", pages: Any = 1) -> str:
        page = await self._page(None)
        sign = {"down": 1, "up": -1, "runter": 1, "hoch": -1}.get(direction.lower())
        if sign is None:
            raise ToolError('"dir" muss down oder up sein.')
        try:
            amount = min(max(float(pages), 0.2), 10.0)
        except (TypeError, ValueError):
            amount = 1.0
        width, height = await self._viewport(page)
        await page.mouse.move(width // 2, height // 2)
        await page.mouse.wheel(0, sign * int(height * 0.8 * amount))
        await asyncio.sleep(0.4)
        y, end = await page.evaluate(
            "() => [Math.round(window.scrollY), Math.max(0, Math.round(document.documentElement.scrollHeight - window.innerHeight))]"
        )
        return f"Scrollposition {y} von {end}"

    # -- for the UI -------------------------------------------------------------------
    async def describe_ref(self, ref: str) -> str:
        try:
            if not self.connected or self._active is None:
                return ""
            return str(await self._active.evaluate("(ref) => window.__cc ? window.__cc.describe(ref) : ''", ref))
        except Exception:
            return ""
