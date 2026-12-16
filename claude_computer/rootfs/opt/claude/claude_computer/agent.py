"""The agent: runs Claude against the desktop, the browser and the shell, and reports to the UI and Home Assistant."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

import anthropic
from anthropic import AsyncAnthropic
from anthropic.tools import ToolError
from anthropic.tools.browser import BetaLocalFilePolicy
from anthropic.types.beta import BetaToolUseBlock

from . import config
from .bash_tool import BashSession
from .browser import PlaywrightBrowser, make_url_policy
from .desktop import XdoDesktop
from .sperre import RemoteLease
from .prompts import ASK_USER_TOOL, BASH_TOOL, context_note, system_prompt
from .store import IMAGE_NOTE, Session, Store

log = logging.getLogger("claude.agent")

Broadcast = Callable[[dict[str, Any]], Awaitable[None]]

STATUS_TEXT = {
    "idle": "bereit",
    "running": "arbeitet",
    "waiting": "wartet auf Antwort",
    "paused": "pausiert",
    "error": "Fehler",
}
VISUAL_MEMBERS = {
    "left_click", "right_click", "middle_click", "double_click", "triple_click", "left_click_drag",
    "left_mouse_down", "left_mouse_up", "scroll", "type", "key", "hold_key", "navigate", "scroll_to",
    "form_input", "new_tab", "switch_tab", "close_tab", "hover", "mouse_move", "wait",
}
CAPTURE_MEMBERS = {"screenshot", "zoom"}
NOT_EXECUTED = "Not executed: an earlier computer action in this turn failed."
BROWSER_NOT_EXECUTED = "Not executed: an earlier action in this turn failed."
DIRECTIONS = {"up": "nach oben", "down": "nach unten", "left": "nach links", "right": "nach rechts"}
# Confirmations from the SDK that carry no information for a chat ("Clicked.", "Pressed Return.", ...).
TRIVIAL_RESULT = re.compile(
    r"^(Clicked|Right-clicked|Middle-clicked|Double-clicked|Triple-clicked|Hovered|Dragged|Typed|Uploaded"
    r"|Moved the mouse|(Left )?[Mm]ouse button (pressed|released)|Pressed [^\n]*|Held [^\n]*|Waited [^\n]*"
    r"|Scrolled [^\n]*|Set the value of [^\n]*)\.$"
)
NAV_FAILED = re.compile(r"\(HTTP [45]\d\d\)")
REMOTE_READ_ONLY = {
    ("page", "find"), ("page", "read"), ("page", "elements"), ("page", "tabs"), ("browser", "read_page"), ("browser", "find"),
    ("browser", "get_page_text"), ("browser", "list_tabs"), ("browser", "screenshot"), ("browser", "zoom"),
    ("computer", "cursor_position"), ("computer", "screenshot"), ("computer", "zoom"),
}


def _change_line(change: Any) -> str:
    """One short line for something that happened in the browser on the side (dialog, download, new tab)."""
    data = change if isinstance(change, dict) else (change.to_dict() if hasattr(change, "to_dict") else {})
    kind = str(data.get("type", ""))
    if kind == "tab_opened":
        return f"Neuer Tab: {data.get('tab_id', '')}"
    if "dialog" in kind or "kind" in data and "message" in data:
        return _short(f"Dialog weggeklickt ({data.get('kind', '')}): {data.get('message', '')}", 200)
    if kind == "download_completed":
        return _short(f"Download fertig: {data.get('path') or data.get('url', '')} ({data.get('size_bytes', '?')} Bytes)", 220)
    if kind == "download_failed":
        return _short(f"Download fehlgeschlagen: {data.get('url', '')}", 200)
    if kind == "download_started":
        return ""
    details = ", ".join(f"{k}={v}" for k, v in data.items() if k != "type" and v not in (None, ""))
    return _short(f"{kind}: {details}", 200)


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return min(max(int(value), low), high)
    except (TypeError, ValueError):
        return default


SPEICHERWACHE_STATUS = "/share/claude_computer/speicherwache.json"
SPEICHER_SENSOR = "sensor.claude_computer_speicher"
SPEICHER_INTERVALL = 60.0
# Ab wann Flo eine Nachricht bekommt: angehalten 30 min, gebremst 2 h am Stück (sanft: nie)
SPEICHER_WARNUNG = {"stopp": 30 * 60.0, "bremse": 120 * 60.0}


def speicherwache_modus() -> str:
    """Zustand der Speicherwache (normal, sanft, bremse, stopp); normal, wenn sie nichts Aktuelles meldet."""
    try:
        if time.time() - os.path.getmtime(SPEICHERWACHE_STATUS) > 60:
            return "normal"
        with open(SPEICHERWACHE_STATUS) as handle:
            return str(json.load(handle).get("modus", "normal"))
    except (OSError, ValueError, AttributeError):
        return "normal"


async def wait_for_memory(max_wait: float = 240.0) -> str:
    """Wartet ohne Kosten, solange die Speicherwache den Desktop angehalten hat.

    Gebremst laufen Aktionen weiter, nur langsamer. Angehalten wuerden sie in Zeitueberschreitungen
    laufen, deshalb wartet die App hier selbst, statt Claude immer wieder nachfragen zu lassen.
    """
    start = time.monotonic()
    modus = speicherwache_modus()
    waited = False
    while modus == "stopp" and time.monotonic() - start < max_wait:
        waited = True
        await asyncio.sleep(5)
        modus = speicherwache_modus()
    secs = int(time.monotonic() - start)
    if modus == "stopp":
        return (f"Hinweis: Speicher knapp, der Desktop ist seit über {secs} s angehalten (Speicherwache). "
                "Nichts ist verloren. Die Aktion lief trotzdem, kann aber unvollständig sein. "
                "Nicht neu anfangen, später dieselbe Aktion wiederholen.")
    if modus == "bremse":
        return ("Hinweis: Speicher knapp, der Desktop läuft gebremst (Speicherwache). Alles bleibt erhalten, "
                "Aktionen dauern nur länger. Nicht neu anfangen.")
    if waited:
        return f"Hinweis: {secs} s gewartet, bis die Speicherwache den Desktop wieder freigegeben hat."
    return ""


class StopRun(Exception):
    """Ends a run early with a message for the user."""


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _plain(text: str) -> str:
    """Markdown to plain text for push notifications."""
    import re

    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"[*_`]{1,3}([^*_`]+)[*_`]{1,3}", r"\1", text)
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*]\s+", "• ", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _host(url: str) -> str:
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
        path = parts.path if parts.path not in ("", "/") else ""
        return _short((parts.hostname or url) + path, 60)
    except ValueError:
        return _short(url, 60)


class Hub:
    """Fan-out of UI events to all open browser tabs."""

    def __init__(self) -> None:
        self.clients: dict[Any, bool] = {}

    def add(self, ws: Any) -> None:
        self.clients[ws] = True

    def remove(self, ws: Any) -> None:
        self.clients.pop(ws, None)

    def set_visible(self, ws: Any, visible: bool) -> None:
        if ws in self.clients:
            self.clients[ws] = visible

    def anyone_watching(self) -> bool:
        return any(self.clients.values())

    async def send(self, payload: dict[str, Any]) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.remove(ws)


class Agent:
    def __init__(self, store: Store, hub: Hub, options: config.Options) -> None:
        self.store = store
        self.hub = hub
        self.options = options
        self.ha: Any = None
        self.client = AsyncAnthropic(api_key=options.api_key or "missing", max_retries=4, timeout=600.0)
        self.session: Session = store.load(store.current_id()) or store.new_session(options.model)
        if not self.session.model:
            self.session.model = options.model
        self.status = "idle"
        self.detail = ""
        self.run_task: asyncio.Task | None = None
        self.queue: list[tuple[str, bool, str]] = []
        self.inbox: list[str] = []
        self.question: dict[str, Any] | None = None
        self._answer: asyncio.Future | None = None
        self.user_control = False
        self._control_free = asyncio.Event()
        self._control_free.set()
        self.run_started = 0.0
        self.run_cost = 0.0
        self.run_steps = 0
        self.run_source = "ui"
        self.cost_budget = options.max_cost_usd
        self.step_budget = options.max_steps
        self.reply_offered_at = 0.0
        self._ha_state = ""
        self._ha_sent = 0.0
        self._remote_lock = asyncio.Lock()
        self._remote_running = ""
        self.lease = RemoteLease()
        self._remote_counter = 0
        self.remote_view: tuple[int, int, int, int] | None = None
        self.system = system_prompt(
            width=options.screen_width,
            height=options.screen_height,
            home=str(config.HOME_DIR),
            downloads=str(config.DOWNLOADS_DIR),
            uploads=str(config.UPLOADS_DIR),
            share=str(config.SHARE_DIR),
            allow_local=options.allow_local_network,
        )
        self.desktop = XdoDesktop(
            display=config.DISPLAY,
            width=options.screen_width,
            height=options.screen_height,
            confirm=self._confirm,
        )
        self.browser = PlaywrightBrowser(
            cdp_url=config.CDP_URL,
            downloads_dir=config.DOWNLOADS_DIR,
            url_policy=make_url_policy(lambda: self.options.allow_local_network),
            file_policy=BetaLocalFilePolicy(
                upload_roots=[str(config.UPLOADS_DIR)],
                download_dir=str(config.DOWNLOADS_DIR),
                expose_download_paths=True,
            ),
            configs={"file_upload": {"enabled": True}},
            confirm=self._confirm,
        )
        self.bash = BashSession(user=config.BASH_USER, home=config.HOME_DIR, display=config.DISPLAY)

    # -- lifecycle ------------------------------------------------------------------
    async def start(self) -> None:
        for directory in (config.DOWNLOADS_DIR, config.UPLOADS_DIR):
            directory.mkdir(parents=True, exist_ok=True)
        interrupted = False
        for event in self.session.events:
            if event.get("type") == "action" and event.get("state") == "running":
                event["state"] = "error"
                event["detail"] = "abgebrochen"
                interrupted = True
        if interrupted:
            await self._emit({"type": "notice", "text": "Die App wurde neu gestartet, die letzte Aufgabe wurde unterbrochen."})
            self._repair()
            self.store.save(self.session)
        await self._publish_status()
        self._speicher_task = asyncio.create_task(self._speicher_loop(), name="speicher-sensor")

    async def _speicher_loop(self) -> None:
        """Speicherwache und Pi-Sperre als Sensor nach Home Assistant; Nachricht, wenn der Desktop lange hängt."""
        hang_since = 0.0
        warned = False
        while True:
            try:
                await asyncio.sleep(SPEICHER_INTERVALL)
                try:
                    with open(SPEICHERWACHE_STATUS) as handle:
                        werte = json.load(handle)
                except (OSError, ValueError):
                    werte = {}
                modus = speicherwache_modus()
                lange = SPEICHER_WARNUNG.get(modus)
                if lange is None:
                    hang_since = 0.0
                    if warned and self.ha is not None:
                        await self.ha.clear_notification(tag="claude_speicher")
                    warned = False
                elif not hang_since:
                    hang_since = time.monotonic()
                if self.ha is None or not self.ha.enabled:
                    continue
                attrs = {
                    "friendly_name": "Claude Computer Speicher",
                    "icon": "mdi:memory",
                    "frei_mb": werte.get("frei_mb"),
                    "swap_frei_mb": werte.get("swap_frei_mb"),
                    "desktop_mb": werte.get("vm_mb"),
                    "budget_mb": werte.get("budget_mb"),
                    "minuten_in_modus": int((time.monotonic() - hang_since) // 60) if hang_since else 0,
                    **self.lease.info(),
                }
                await self.ha.set_state(SPEICHER_SENSOR, modus, attrs)
                if lange is not None and not warned and time.monotonic() - hang_since > lange:
                    wort = "angehalten" if modus == "stopp" else "gebremst"
                    minuten = int(lange // 60)
                    warned = await self.ha.notify(
                        "Claude Computer hängt",
                        f"Der Desktop ist seit über {minuten} Minuten {wort}, weil der Speicher knapp ist. "
                        "Nichts ist verloren. Wenn ein schwerer Tab offen ist, den du nicht mehr brauchst, "
                        "kannst du ihn über „Selbst steuern“ schließen.",
                        tag="claude_speicher",
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Speicher-Sensor fehlgeschlagen")

    async def close(self) -> None:
        if getattr(self, "_speicher_task", None):
            self._speicher_task.cancel()
        if self.run_task:
            self.run_task.cancel()
        await self.bash.close()
        try:
            await self.browser.close()
        except Exception:
            pass

    def _confirm(self, context: Any) -> bool:
        if self.user_control:
            raise ToolError("The user is controlling the computer right now. Wait a moment, then continue.")
        return True

    # -- UI state ---------------------------------------------------------------------
    def settings(self) -> dict[str, Any]:
        o = self.options
        return {
            "model": o.model,
            "model_label": o.model_label,
            "effort": o.effort,
            "show_thinking": o.show_thinking,
            "notify_service": o.notify_service,
            "screen": [o.screen_width, o.screen_height],
            "max_cost_usd": o.max_cost_usd,
            "max_steps": o.max_steps,
            "allow_local_network": o.allow_local_network,
            "api_key_set": bool(o.api_key),
            "version": config.VERSION,
        }

    def snapshot(self) -> dict[str, Any]:
        s = self.session
        return {
            "t": "snapshot",
            "status": self.status,
            "detail": self.detail,
            "session": {**s.summary(), "events": s.events[-400:]},
            "question": self.question,
            "user_control": self.user_control,
            "queue": len(self.queue),
            "costs": {"today": round(self.store.cost_today(), 4), "month": round(self.store.cost_month(), 4)},
            "run": self._run_info(),
            "settings": self.settings(),
            "models": [{"id": key, "label": value["label"]} for key, value in config.MODELS.items()],
            "ha": {"connected": bool(self.ha and self.ha.connected), "enabled": bool(self.ha and self.ha.enabled)},
        }

    def _run_info(self) -> dict[str, Any] | None:
        if not self.run_task or self.run_task.done() or self.status == "idle":
            return None
        return {"started": self.run_started, "cost": round(self.run_cost, 4), "steps": self.run_steps}

    async def _publish_status(self) -> None:
        await self.hub.send(
            {
                "t": "status",
                "status": self.status,
                "detail": self.detail,
                "user_control": self.user_control,
                "queue": len(self.queue),
                "run": self._run_info(),
                "costs": {"today": round(self.store.cost_today(), 4), "month": round(self.store.cost_month(), 4)},
                "session": self.session.summary(),
            }
        )
        state = STATUS_TEXT.get(self.status, self.status)
        now = time.time()
        if self.ha and (state != self._ha_state or now - self._ha_sent > 20):
            self._ha_state, self._ha_sent = state, now
            await self.ha.set_status(
                state,
                {
                    "aufgabe": self.session.title,
                    "detail": _short(self.detail, 200),
                    "schritte": self.run_steps,
                    "kosten_aufgabe_usd": round(self.run_cost, 4),
                    "kosten_heute_usd": round(self.store.cost_today(), 4),
                    "modell": config.MODELS.get(self.session.model, {}).get("label", self.session.model),
                },
            )

    async def _set_status(self, status: str, detail: str = "") -> None:
        self.status = status
        self.detail = detail
        await self._publish_status()

    async def _emit(self, event: dict[str, Any]) -> dict[str, Any]:
        s = self.session
        event = {"id": s.next_event_id, "ts": time.time(), **event}
        s.next_event_id += 1
        s.events.append(event)
        if len(s.events) > 1500:
            del s.events[:300]
        await self.hub.send({"t": "event", "event": event})
        return event

    async def _update(self, event: dict[str, Any], **changes: Any) -> None:
        event.update(changes)
        await self.hub.send({"t": "event_update", "id": event["id"], "changes": changes})

    # -- entry points -------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.run_task is not None and not self.run_task.done()

    async def submit(self, text: str, *, new_session: bool = False, source: str = "ui", model: str | None = None) -> str:
        text = text.strip()
        if not text:
            return "empty"
        if self.question is not None and not new_session:
            await self.answer(self.question["id"], text)
            return "answered"
        if self.busy:
            if new_session:
                self.queue.append((text, True, source))
                await self._emit({"type": "notice", "text": f"In der Warteschlange: {_short(text, 80)}"})
                await self._publish_status()
                return "queued"
            self.inbox.append(text)
            await self._emit({"type": "user", "text": text, "hint": True, "source": source})
            return "steered"
        if new_session:
            await self.new_session()
        if model and model in config.MODELS:
            self.session.model = model
        self.run_task = asyncio.create_task(self._run(text, source), name="claude-run")
        return "started"

    async def answer(self, question_id: str, text: str) -> bool:
        if not self.question or self.question.get("id") != question_id or self._answer is None or self._answer.done():
            return False
        self._answer.set_result(text.strip() or "(keine Antwort)")
        return True

    async def stop(self) -> None:
        self.queue.clear()
        if self.busy:
            self.run_task.cancel()  # type: ignore[union-attr]

    async def new_session(self) -> None:
        if self.busy:
            return
        self.store.save(self.session)
        self.session = self.store.new_session(self.options.model)
        await self.hub.send(self.snapshot())
        await self._publish_status()

    async def open_session(self, session_id: str) -> bool:
        if self.busy:
            return False
        session = self.store.load(session_id)
        if session is None:
            return False
        self.store.save(self.session)
        self.session = session
        self.store.set_current(session.id)
        await self.hub.send(self.snapshot())
        await self._publish_status()
        return True

    async def set_control(self, enabled: bool) -> None:
        self.user_control = enabled
        if enabled:
            self._control_free.clear()
        else:
            self._control_free.set()
            if self.status == "paused":
                await self._set_status("running", "macht weiter")
                return
        await self._publish_status()

    async def on_ha_task(self, text: str, new_session: bool) -> None:
        await self._emit({"type": "notice", "text": "Aufgabe aus Home Assistant erhalten."})
        await self.submit(text, new_session=new_session, source="ha")

    async def on_ha_action(self, action: str, reply: str) -> None:
        if action.startswith("CLAUDE_ANSWER_") and self.question:
            try:
                index = int(action.rsplit("_", 1)[1])
                option = self.question.get("options", [])[index]
            except (ValueError, IndexError):
                return
            await self.answer(self.question["id"], option)
        elif action == "CLAUDE_STOP":
            await self.stop()
        elif action == "REPLY" and reply:
            if self.question:
                await self.answer(self.question["id"], reply)
            elif time.time() - self.reply_offered_at < 48 * 3600:
                await self.submit(reply, source="notification")

    # -- notifications ----------------------------------------------------------------------
    async def _notify(self, title: str, message: str, *, actions: list[dict[str, str]] | None, important: bool, force: bool) -> None:
        if not self.ha or not self.ha.enabled:
            return
        if not force and self.hub.anyone_watching():
            return
        if actions and any(a.get("action") == "REPLY" for a in actions):
            self.reply_offered_at = time.time()
        await self.ha.notify(title, _plain(message), actions=actions, important=important)

    # -- the run --------------------------------------------------------------------------------
    def _append_user(self, blocks: list[dict[str, Any]]) -> None:
        messages = self.session.messages
        if messages and messages[-1].get("role") == "user":
            content = messages[-1]["content"]
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            messages[-1]["content"] = content + blocks
        else:
            messages.append({"role": "user", "content": blocks})

    def _repair(self) -> None:
        """Answer tool calls that were left open by a stop or a restart."""
        messages = self.session.messages
        if not messages or messages[-1].get("role") != "assistant":
            return
        results = []
        for block in messages[-1].get("content", []):
            if isinstance(block, dict) and block.get("type") == "tool_use":
                result = {
                    "type": "tool_result",
                    "tool_use_id": block["id"],
                    "content": "Not executed: the user stopped the task.",
                    "is_error": True,
                }
                if block.get("toolset_name"):
                    result["toolset_name"] = block["toolset_name"]
                results.append(result)
        if results:
            messages.append({"role": "user", "content": results})

    def _prune_images(self) -> None:
        found: list[tuple[list, int]] = []

        def collect(blocks: list) -> None:
            for index, block in enumerate(blocks):
                if isinstance(block, dict):
                    if block.get("type") == "image":
                        found.append((blocks, index))
                    elif block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                        collect(block["content"])

        for message in self.session.messages:
            if message.get("role") == "user" and isinstance(message.get("content"), list):
                collect(message["content"])
        if len(found) <= config.IMAGES_KEEP_MAX:
            return
        for blocks, index in found[: len(found) - config.IMAGES_KEEP_AFTER_PRUNE]:
            blocks[index] = {"type": "text", "text": IMAGE_NOTE}

    def _tools(self) -> list[Any]:
        return [self.desktop.to_dict(), self.browser.to_dict(), BASH_TOOL, ASK_USER_TOOL]

    async def _call_model(self) -> Any:
        params: dict[str, Any] = {
            "model": self.session.model or self.options.model,
            "max_tokens": 16000,
            "system": [{"type": "text", "text": self.system}],
            "tools": self._tools(),
            "messages": self.session.messages,
            "output_config": {"effort": self.options.effort},
            "cache_control": {"type": "ephemeral"},
        }
        if self.options.show_thinking:
            params["thinking"] = {"type": "adaptive", "display": "summarized"}
        return await self.client.beta.messages.create(**params)

    async def _account(self, usage: Any) -> None:
        if usage is None:
            return
        fresh = int(getattr(usage, "input_tokens", 0) or 0)
        written = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        read = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        out = int(getattr(usage, "output_tokens", 0) or 0)
        price = config.price_for(self.session.model, fresh + written + read)
        cost = (fresh * price[0] + written * price[1] + read * price[2] + out * price[3]) / 1_000_000
        self.run_cost += cost
        self.session.cost += cost
        self.store.add_cost(cost)

    async def _check_budget(self) -> None:
        over_cost = self.run_cost >= self.cost_budget
        over_steps = self.run_steps >= self.step_budget
        if not (over_cost or over_steps):
            return
        if over_cost:
            reason = f"Diese Aufgabe hat bisher {self.run_cost:.2f} $ gekostet (Limit {self.cost_budget:.2f} $)."
        else:
            reason = f"Ich habe {self.run_steps} Schritte gebraucht (Limit {self.step_budget})."
        answer = await self._ask_user(
            f"{reason} Soll ich weitermachen?", ["Weitermachen", "Stoppen"], kind="approval", internal=True
        )
        if answer.strip().lower().startswith(("weiter", "ja", "yes", "ok", "mach")):
            if over_cost:
                self.cost_budget += self.options.max_cost_usd
            if over_steps:
                self.step_budget += self.options.max_steps
            return
        raise StopRun("Gestoppt, weil das Limit erreicht war.")

    async def _run(self, text: str, source: str) -> None:
        s = self.session
        self.run_started = time.time()
        self.run_cost = 0.0
        self.run_steps = 0
        self.run_source = source
        self.cost_budget = self.options.max_cost_usd
        self.step_budget = self.options.max_steps
        self.inbox.clear()
        if not self.options.api_key:
            await self._emit({"type": "user", "text": text, "source": source})
            await self._emit(
                {
                    "type": "error",
                    "text": "Es ist kein API-Schlüssel eingetragen. Trage ihn unter Einstellungen → Apps → Claude Computer → Konfiguration ein und starte die App neu.",
                }
            )
            return
        self._repair()
        self._append_user([{"type": "text", "text": context_note()}, {"type": "text", "text": text}])
        if s.title == "Neue Aufgabe":
            s.title = _short(text, 70)
        await self._emit({"type": "user", "text": text, "source": source})
        await self._set_status("running", _short(text, 120))
        final_text = ""
        try:
            while True:
                await self._check_budget()
                self._prune_images()
                await self._set_status("running", "denkt nach")
                response = await self._call_model()
                await self._account(response.usage)
                self.run_steps += 1
                s.steps += 1
                s.messages.append({"role": "assistant", "content": [block.to_dict() for block in response.content]})
                final = response.stop_reason != "tool_use"
                texts = await self._emit_blocks(response.content, final=final)
                if response.stop_reason == "tool_use":
                    results = await self._run_tools(response.content)
                    hints = self._drain_inbox()
                    s.messages.append({"role": "user", "content": results + hints})
                    self.store.save(s, with_messages=False)
                    continue
                if response.stop_reason == "max_tokens":
                    for text_block in texts:
                        await self._emit({"type": "assistant", "text": text_block})
                    self._append_user([{"type": "text", "text": "Bitte fahre fort."}])
                    continue
                if response.stop_reason == "pause_turn":
                    continue
                hints = self._drain_inbox()
                if hints:
                    for text_block in texts:
                        await self._emit({"type": "assistant", "text": text_block})
                    self._append_user(hints)
                    continue
                if response.stop_reason == "refusal":
                    await self._emit({"type": "error", "text": "Claude hat diese Aufgabe abgelehnt."})
                final_text = "\n\n".join(texts).strip()
                break
            await self._finish(final_text)
        except asyncio.CancelledError:
            self._repair()
            await self._emit({"type": "notice", "text": "Gestoppt."})
            await self._end_run()
        except StopRun as stop:
            self._repair()
            await self._emit({"type": "notice", "text": str(stop)})
            await self._end_run()
        except anthropic.AuthenticationError:
            await self._fail("Der API-Schlüssel wurde abgelehnt. Prüfe ihn in der App-Konfiguration.")
        except anthropic.PermissionDeniedError as exc:
            await self._fail(f"Keine Berechtigung für diese Anfrage: {exc.message}")
        except anthropic.BadRequestError as exc:
            message = str(exc.message)
            if "credit" in message.lower() or "balance" in message.lower():
                await self._fail("Dein API-Guthaben ist aufgebraucht. Lade es unter platform.claude.com/spending/billing auf.")
            else:
                await self._fail(f"Die Anfrage wurde abgelehnt: {_short(message, 400)}")
        except anthropic.APIStatusError as exc:
            await self._fail(f"Die Claude-API meldet einen Fehler ({exc.status_code}): {_short(str(exc.message), 300)}")
        except anthropic.APIConnectionError:
            await self._fail("Die Claude-API ist nicht erreichbar. Prüfe die Internetverbindung.")
        except Exception as exc:
            log.exception("Run failed")
            await self._fail(f"Unerwarteter Fehler: {_short(repr(exc), 300)}")

    def _drain_inbox(self) -> list[dict[str, Any]]:
        hints, self.inbox = self.inbox, []
        return [
            {"type": "text", "text": f"[Neue Nachricht vom Nutzer, während du arbeitest]: {hint}"} for hint in hints
        ]

    async def _emit_blocks(self, content: list[Any], *, final: bool) -> list[str]:
        texts = []
        for block in content:
            kind = getattr(block, "type", "")
            if kind == "thinking" and self.options.show_thinking:
                text = (getattr(block, "thinking", "") or "").strip()
                if text:
                    await self._emit({"type": "thinking", "text": text})
            elif kind == "text":
                text = (getattr(block, "text", "") or "").strip()
                if text:
                    texts.append(text)
                    if not final:
                        await self._emit({"type": "assistant", "text": text})
        return texts

    async def _finish(self, final_text: str) -> None:
        duration = time.time() - self.run_started
        text = final_text or "Fertig."
        await self._emit(
            {
                "type": "answer",
                "text": text,
                "cost": round(self.run_cost, 4),
                "duration": round(duration, 1),
                "steps": self.run_steps,
                "model": config.MODELS.get(self.session.model, {}).get("label", self.session.model),
            }
        )
        await self._notify(
            "Claude ist fertig",
            text,
            actions=[{"action": "REPLY", "title": "Antworten"}, {"action": "URI", "title": "Öffnen", "uri": self.ha.panel_path if self.ha else "/"}],
            important=False,
            force=self.run_source != "ui",
        )
        await self._end_run()

    async def _fail(self, message: str) -> None:
        await self._emit({"type": "error", "text": message})
        await self._notify("Claude: Fehler", message, actions=None, important=False, force=self.run_source != "ui")
        await self._end_run()

    async def _end_run(self) -> None:
        self.question = None
        self.inbox.clear()
        self.store.save(self.session)
        await self._set_status("idle", "")
        if self.queue:
            text, new, source = self.queue.pop(0)
            asyncio.get_running_loop().call_soon(lambda: asyncio.ensure_future(self._start_queued(text, new, source)))

    async def _start_queued(self, text: str, new: bool, source: str) -> None:
        await asyncio.sleep(0.2)
        if not self.busy:
            await self.submit(text, new_session=new, source=source)

    # -- questions ---------------------------------------------------------------------------
    async def _ask_user(self, question: str, options: list[str], *, kind: str, internal: bool = False) -> str:
        options = [_short(option, 40) for option in options if str(option).strip()][:3]
        event = await self._emit({"type": "question", "question": question, "options": options, "kind": kind})
        qid = f"q{event['id']}"
        event["qid"] = qid
        self.question = {"id": qid, "question": question, "options": options, "kind": kind, "event": event["id"]}
        loop = asyncio.get_running_loop()
        self._answer = loop.create_future()
        await self.hub.send({"t": "question", "question": self.question})
        await self._set_status("waiting", _short(question, 160))
        actions = [{"action": f"CLAUDE_ANSWER_{index}", "title": option} for index, option in enumerate(options[:2])]
        actions.append({"action": "REPLY", "title": "Antworten"})
        await self._notify("Claude fragt", question, actions=actions, important=True, force=False)
        try:
            answer = await self._answer
        finally:
            self.question = None
            self._answer = None
            await self.hub.send({"t": "question", "question": None})
        await self._update(event, answered=answer)
        if self.ha and self.ha.enabled and self.ha.notify_services:
            asyncio.ensure_future(self.ha.clear_notification())
        await self._set_status("running", "macht weiter")
        return answer

    # -- tools --------------------------------------------------------------------------------
    async def _wait_for_control(self) -> None:
        if self.user_control:
            await self._set_status("paused", "Du steuerst gerade selbst")
            await self._control_free.wait()
            await self._set_status("running", "macht weiter")

    def _label(self, toolset: str | None, name: str, data: dict[str, Any], described: str = "") -> tuple[str, str]:
        """German label and icon for an action."""
        def at(point: Any) -> str:
            if isinstance(point, (list, tuple)) and len(point) == 2:
                return f"({point[0]}, {point[1]})"
            return ""

        def target(value: Any) -> str:
            if isinstance(value, dict):
                if value.get("type") == "ref":
                    return f"„{described}“" if described else str(value.get("ref", ""))
                return f"({value.get('x')}, {value.get('y')})"
            return ""

        if toolset == "browser":
            if name == "navigate":
                url = str(data.get("url", ""))
                return {"back": ("Geht eine Seite zurück", "back"), "forward": ("Geht eine Seite vor", "forward"), "reload": ("Lädt die Seite neu", "reload")}.get(url, (f"Öffnet {_host(url)}", "globe"))
            mapping = {
                "read_page": ("Liest die Seite", "read"),
                "get_page_text": ("Liest den Seitentext", "read"),
                "find": (f"Sucht „{_short(data.get('query', ''), 50)}“", "search"),
                "screenshot": ("Schaut sich die Seite an", "camera"),
                "zoom": ("Schaut genauer hin", "zoom"),
                "left_click": (f"Klickt auf {target(data.get('target'))}", "click"),
                "double_click": (f"Doppelklick auf {target(data.get('target'))}", "click"),
                "triple_click": (f"Markiert {target(data.get('target'))}", "click"),
                "right_click": (f"Rechtsklick auf {target(data.get('target'))}", "click"),
                "middle_click": (f"Mittelklick auf {target(data.get('target'))}", "click"),
                "hover": (f"Zeigt auf {target(data.get('target'))}", "pointer"),
                "form_input": (f"Füllt {target(data.get('target'))} aus", "type"),
                "type": (f"Tippt „{_short(data.get('text', ''), 50)}“", "type"),
                "key": (f"Taste {data.get('text', '')}", "key"),
                "hold_key": (f"Hält {data.get('text', '')}", "key"),
                "scroll": (f"Scrollt {DIRECTIONS.get(str(data.get('scroll_direction')), '')}", "scroll"),
                "scroll_to": (f"Scrollt zu {target(data.get('target'))}", "scroll"),
                "wait": (f"Wartet {data.get('duration', '')} s", "wait"),
                "new_tab": ("Öffnet einen neuen Tab", "tab"),
                "switch_tab": ("Wechselt den Tab", "tab"),
                "close_tab": ("Schließt einen Tab", "tab"),
                "list_tabs": ("Prüft die Tabs", "tab"),
                "file_upload": ("Lädt eine Datei hoch", "upload"),
                "left_click_drag": ("Zieht mit der Maus", "pointer"),
                "left_mouse_down": ("Drückt die Maustaste", "pointer"),
                "left_mouse_up": ("Lässt die Maustaste los", "pointer"),
                "mouse_move": ("Bewegt die Maus", "pointer"),
            }
            return mapping.get(name, (name, "dot"))
        if toolset == "computer":
            mapping = {
                "screenshot": ("Schaut auf den Bildschirm", "camera"),
                "zoom": ("Schaut genauer hin", "zoom"),
                "left_click": (f"Klick {at(data.get('coordinate'))}".strip(), "click"),
                "right_click": (f"Rechtsklick {at(data.get('coordinate'))}".strip(), "click"),
                "middle_click": (f"Mittelklick {at(data.get('coordinate'))}".strip(), "click"),
                "double_click": (f"Doppelklick {at(data.get('coordinate'))}".strip(), "click"),
                "triple_click": (f"Dreifachklick {at(data.get('coordinate'))}".strip(), "click"),
                "left_click_drag": ("Zieht mit der Maus", "pointer"),
                "mouse_move": (f"Bewegt die Maus {at(data.get('coordinate'))}".strip(), "pointer"),
                "left_mouse_down": ("Drückt die Maustaste", "pointer"),
                "left_mouse_up": ("Lässt die Maustaste los", "pointer"),
                "scroll": (f"Scrollt {DIRECTIONS.get(str(data.get('scroll_direction')), '')}", "scroll"),
                "type": (f"Tippt „{_short(data.get('text', ''), 50)}“", "type"),
                "key": (f"Taste {data.get('text', '')}", "key"),
                "hold_key": (f"Hält {data.get('text', '')}", "key"),
                "wait": (f"Wartet {data.get('duration', '')} s", "wait"),
                "cursor_position": ("Prüft die Mausposition", "pointer"),
            }
            return mapping.get(name, (name, "dot"))
        if name == "bash":
            if data.get("restart"):
                return ("Startet das Terminal neu", "terminal")
            first = str(data.get("command", "")).strip().splitlines()[0] if str(data.get("command", "")).strip() else ""
            return (f"Terminal: {_short(first, 70)}", "terminal")
        return (name, "dot")

    def _save_images(self, result: dict[str, Any]) -> str | None:
        content = result.get("content")
        if not isinstance(content, list):
            return None
        shot = None
        for block in content:
            if isinstance(block, dict) and block.get("type") == "image":
                source = block.get("source") or {}
                if source.get("type") != "base64":
                    continue
                try:
                    raw = base64.b64decode(source.get("data", ""))
                except ValueError:
                    continue
                if source.get("media_type") != "image/jpeg":
                    raw = self._to_jpeg(raw)
                if raw:
                    shot = self.store.save_shot(self.session, raw)
        return shot

    @staticmethod
    def _to_jpeg(raw: bytes) -> bytes:
        import io

        from PIL import Image

        try:
            image = Image.open(io.BytesIO(raw)).convert("RGB")
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=80)
            return buffer.getvalue()
        except Exception:
            return b""

    @staticmethod
    def _result_text(result: dict[str, Any]) -> str:
        content = result.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\n".join(str(block.get("text", "")) for block in content if isinstance(block, dict) and block.get("type") == "text")
        return ""

    async def _run_tools(self, content: list[Any]) -> list[dict[str, Any]]:
        # Hat die Speicherwache den Desktop angehalten, wartet die App, statt Werkzeuge ins Leere laufen zu lassen
        await wait_for_memory(max_wait=1800.0)
        results: list[dict[str, Any]] = []
        failed: set[str] = set()
        needs_capture: dict[str, tuple[int, dict[str, Any]]] = {}
        for block in content:
            if getattr(block, "type", "") != "tool_use":
                continue
            toolset = getattr(block, "toolset_name", None)
            name = block.name
            data = block.input if isinstance(block.input, dict) else {}
            if toolset in ("computer", "browser"):
                if toolset in failed:
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "toolset_name": toolset,
                            "is_error": True,
                            "content": NOT_EXECUTED if toolset == "computer" else BROWSER_NOT_EXECUTED,
                        }
                    )
                    continue
                await self._wait_for_control()
                described = ""
                target = data.get("target")
                if toolset == "browser" and isinstance(target, dict) and target.get("type") == "ref":
                    described = await self.browser.describe_ref(str(target.get("ref")))
                    described = _short(described.split(" ", 1)[1].strip('"') if " " in described else described, 50)
                label, icon = self._label(toolset, name, data, described)
                event = await self._emit({"type": "action", "tool": toolset, "name": name, "label": label, "icon": icon, "state": "running"})
                await self._set_status("running", label)
                toolset_obj = self.desktop if toolset == "computer" else self.browser
                try:
                    result = dict(await toolset_obj.tool_result(block))
                except asyncio.CancelledError:
                    await self._update(event, state="error", detail="abgebrochen")
                    raise
                except Exception as exc:
                    log.exception("toolset call failed")
                    result = {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "toolset_name": toolset,
                        "is_error": True,
                        "content": f"The action failed: {type(exc).__name__}",
                    }
                is_error = bool(result.get("is_error"))
                if is_error:
                    failed.add(toolset)
                shot = self._save_images(result)
                changes: dict[str, Any] = {"state": "error" if is_error else "done"}
                if shot:
                    changes["shot"] = shot
                if is_error:
                    changes["detail"] = _short(self._result_text(result), 300)
                elif name in ("read_page", "find", "get_page_text"):
                    changes["detail"] = _short(self._result_text(result), 600)
                await self._update(event, **changes)
                results.append(result)
                if name in CAPTURE_MEMBERS:
                    needs_capture.pop(toolset, None)
                elif name in VISUAL_MEMBERS and not is_error:
                    needs_capture[toolset] = (len(results) - 1, event)
            elif name == "bash":
                await self._wait_for_control()
                label, icon = self._label(None, name, data)
                event = await self._emit({"type": "action", "tool": "bash", "name": name, "label": label, "icon": icon, "state": "running", "command": _short(str(data.get("command", "")), 2000)})
                await self._set_status("running", label)
                if data.get("restart"):
                    await self.bash.restart()
                    output, is_error = "The shell was restarted.", False
                else:
                    output, is_error = await self.bash.run(str(data.get("command", "")))
                await self._update(event, state="error" if is_error else "done", detail=_short(output, 1500))
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error})
            elif name == "ask_user":
                question = str(data.get("question", "")).strip() or "Wie soll ich weitermachen?"
                options = [str(option) for option in (data.get("options") or []) if str(option).strip()]
                answer = await self._ask_user(question, options, kind=str(data.get("kind") or "information"))
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"The user answered: {answer}"})
            else:
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": f"Unknown tool {name}.", "is_error": True})

        for toolset, (index, event) in needs_capture.items():
            try:
                if toolset == "computer":
                    data = await self.desktop.capture_jpeg()
                else:
                    data = await self.browser.capture()
            except Exception:
                continue
            result = results[index]
            blocks = result.get("content")
            if isinstance(blocks, str):
                blocks = [{"type": "text", "text": blocks}]
            elif not isinstance(blocks, list):
                blocks = []
            blocks = list(blocks) + [
                {"type": "text", "text": "Current screen after these actions:" if toolset == "computer" else "Current viewport after these actions:"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(data).decode()}},
            ]
            result["content"] = blocks
            shot = self.store.save_shot(self.session, data)
            await self._update(event, shot=shot)
        return results

    # -- remote control (Claude in a chat drives the desktop through Home Assistant) -----------------
    # Every answer here ends up in a chat, so it is kept as short as possible: no echo of the request,
    # no tab lists, no confirmations that say nothing beyond "it worked".
    def _compact_result(self, toolset: str, name: str, result: dict[str, Any]) -> str:
        content = result.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
        is_error = bool(result.get("is_error"))
        parts: list[str] = []
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text":
                text = str(block.get("text", "")).strip()
                if not text:
                    continue
                if not is_error and (TRIVIAL_RESULT.match(text) or (name == "navigate" and text.startswith("Navigated to") and not NAV_FAILED.search(text))):
                    continue
                parts.append(text)
            elif kind == "image":
                parts.append("[Bild: über ha_get_camera_image ansehen]")
            elif kind == "browser_state":
                if name == "list_tabs":
                    for tab in block.get("tabs") or []:
                        mark = "*" if tab.get("active") else " "
                        parts.append(f"{mark}{tab.get('tab_id')}: {_short(tab.get('title', ''), 50)} | {_short(tab.get('url', ''), 90)}")
                parts.extend(_change_line(change) for change in block.get("state_changes") or [])
            else:
                parts.append(_short(json.dumps(block, ensure_ascii=False), 300))
        text = "\n".join(part for part in parts if part)
        if name == "get_page_text" and len(text) > 6000:
            text = text[:6000] + '\n[gekürzt, weiter mit page read und "from"]'
        return text

    def _remote_view(self, data: dict[str, Any]) -> tuple[bool, str]:
        zoom = data.get("zoom")
        if zoom in (None, "", "full", "voll", False) or zoom == []:
            self.remote_view = None
            return True, ""
        width, height = self.options.screen_width, self.options.screen_height
        try:
            values = [int(round(float(v))) for v in zoom]
        except (TypeError, ValueError):
            values = []
        if len(values) == 2:
            size = data.get("size") if isinstance(data.get("size"), (list, tuple)) else (480, 300)
            try:
                w, h = int(size[0]), int(size[1])
            except (TypeError, ValueError, IndexError):
                w, h = 480, 300
            w, h = min(max(w, 64), width), min(max(h, 48), height)
            x0 = min(max(values[0] - w // 2, 0), width - w)
            y0 = min(max(values[1] - h // 2, 0), height - h)
            region = (x0, y0, x0 + w, y0 + h)
        elif len(values) == 4:
            x0, x1 = sorted((min(max(values[0], 0), width), min(max(values[2], 0), width)))
            y0, y1 = sorted((min(max(values[1], 0), height), min(max(values[3], 0), height)))
            if x1 - x0 < 16 or y1 - y0 < 16:
                return False, "Der Ausschnitt ist zu klein."
            region = (x0, y0, x1, y1)
        else:
            return False, 'zoom erwartet [x, y] (Mitte) oder [x0, y0, x1, y1].'
        self.remote_view = region
        return True, ""

    async def remote_batch(self, actions: list[Any], owner: str = "", force: bool = False) -> str:
        if self.busy:
            return "Fehler: Die App arbeitet gerade selbst an einer Aufgabe. Stoppe sie zuerst."
        blocked = self.lease.check(owner, force)
        if blocked:
            return blocked
        if self._remote_lock.locked() and owner != self._remote_running:
            # Nicht hinten anstellen: sonst laufen Klicks einer anderen Aufgabe irgendwann später los (6.12.)
            who = f"„{self._remote_running}“" if self._remote_running else "einer anderen Aufgabe"
            return (f"Belegt: Gerade läuft noch eine Aktion von {who}. Nichts wurde ausgeführt, "
                    "in einigen Minuten erneut versuchen.")
        self.lease.touch(owner, force)
        lines: list[str] = []
        moved = False
        browser_changed = False
        desktop_changed = False
        async with self._remote_lock:
            self._remote_running = owner
            self.remote_view = None
            await self._set_status("running", "wird aus dem Chat gesteuert")
            try:
                memory_note = await wait_for_memory(max_wait=100.0)
                if memory_note:
                    lines.append(memory_note)
                for index, action in enumerate(actions, start=1):
                    prefix = f"{index}: " if len(actions) > 1 else ""
                    if not isinstance(action, dict):
                        ok, text, tool, name = False, "Jede Aktion muss ein Objekt sein.", "", ""
                    else:
                        tool = str(action.get("tool") or action.get("toolset") or "").strip()
                        name = str(action.get("name") or action.get("action") or "").strip()
                        data = action.get("input") if isinstance(action.get("input"), dict) else {}
                        if tool == "shell" or name == "shell":
                            ok, text = await self._remote_shell(data)
                        elif tool == "view":
                            ok, text = self._remote_view(data)
                        elif tool == "page":
                            ok, text = await self._remote_page(name, data)
                        elif tool in ("computer", "browser") and name:
                            ok, text = await self._remote_tool(tool, name, data)
                        else:
                            ok, text = False, '"tool" muss page, computer, browser, shell oder view sein.'
                    if tool in ("computer", "browser", "page") and (tool, name) not in REMOTE_READ_ONLY:
                        moved = True
                        browser_changed = browser_changed or tool in ("browser", "page")
                        desktop_changed = desktop_changed or tool == "computer"
                    if not ok:
                        lines.append(f"{prefix}Fehler: {text}")
                        if index < len(actions):
                            lines.append(f"{len(actions) - index} weitere nicht ausgeführt.")
                        break
                    if text:
                        lines.append(prefix + text)
                if moved:
                    await self.desktop.wait_stable()
                if browser_changed:
                    page = await self.browser.page_line()
                    if page:
                        lines.append("Seite: " + page)
                elif desktop_changed:
                    window = await self.desktop.active_window()
                    if window:
                        lines.append("Fenster: " + _short(window, 90))
                if self.remote_view:
                    lines.append("Kamera: Ausschnitt [{},{},{},{}]".format(*self.remote_view))
            finally:
                self._remote_running = ""
                self.lease.touch(owner)
                self.store.save(self.session, with_messages=False)
                await self._set_status("idle", "")
        return "\n".join(lines) or "ok"

    async def _remote_shell(self, data: dict[str, Any]) -> tuple[bool, str]:
        command = str(data.get("command", ""))
        try:
            timeout = min(max(float(data.get("timeout", 120)), 1.0), 600.0)
        except (TypeError, ValueError):
            timeout = 120.0
        label, icon = self._label(None, "bash", data)
        event = await self._emit({"type": "action", "tool": "bash", "name": "bash", "label": label, "icon": icon, "state": "running", "command": _short(command, 2000), "remote": True})
        if data.get("restart"):
            await self.bash.restart()
            output, is_error = "Das Terminal wurde neu gestartet.", False
        else:
            output, is_error = await self.bash.run(command, timeout=timeout)
        await self._update(event, state="error" if is_error else "done", detail=_short(output, 1500))
        output = output.strip()
        if len(output) > 6000:
            output = output[:2000] + "\n…[gekürzt]…\n" + output[-3500:]
        return not is_error, output

    async def _remote_page(self, name: str, data: dict[str, Any]) -> tuple[bool, str]:
        if name in ("open", "back", "forward", "reload"):
            url = str(data.get("url") or "") if name == "open" else name
            if not url:
                return False, '"url" fehlt.'
            return await self._remote_tool("browser", "navigate", {"url": url})
        if self.user_control:
            return False, "Der Nutzer steuert den Computer gerade selbst."
        label, icon = self._page_label(name, data)
        event = await self._emit({"type": "action", "tool": "browser", "name": name, "label": label, "icon": icon, "state": "running", "remote": True})
        browser = self.browser
        try:
            if name == "find":
                text = await browser.remote_find(str(data.get("text") or data.get("query") or ""), _int(data.get("limit"), 5, 1, 30))
            elif name == "click":
                text = await browser.remote_click(str(data.get("text") or ""), str(data.get("ref") or ""))
            elif name == "fill":
                text = await browser.remote_fill(
                    str(data.get("field") or ""), str(data.get("ref") or ""), data.get("value", ""), bool(data.get("submit"))
                )
            elif name == "read":
                text = await browser.remote_read(data.get("max", 2000), data.get("from", 0), str(data.get("query") or ""))
            elif name == "elements":
                text = await browser.remote_elements(_int(data.get("limit"), 30, 1, 150))
            elif name == "tabs":
                text = await browser.remote_tabs()
            elif name == "scroll":
                text = await browser.remote_scroll(str(data.get("dir") or data.get("direction") or "down"), data.get("pages", 1))
            else:
                await self._update(event, state="error", detail="unbekannt")
                return False, "page kennt: open, back, find, click, fill, read, elements, scroll, tabs."
            ok = True
        except ToolError as exc:
            ok, text = False, str(exc)
        except Exception as exc:
            log.exception("remote page action failed")
            ok, text = False, f"Fehlgeschlagen: {type(exc).__name__}"
        side = [line for line in (_change_line(change) for change in browser.take_changes()) if line]
        if side:
            text = "\n".join([text, *side]) if text else "\n".join(side)
        changes: dict[str, Any] = {"state": "done" if ok else "error"}
        if not ok or name in ("find", "read", "elements", "tabs"):
            changes["detail"] = _short(text, 600)
        await self._update(event, **changes)
        return ok, text

    @staticmethod
    def _page_label(name: str, data: dict[str, Any]) -> tuple[str, str]:
        what = _short(str(data.get("text") or data.get("field") or data.get("ref") or ""), 50)
        return {
            "find": (f"Sucht „{what}“", "search"),
            "click": (f"Klickt auf „{what}“", "click"),
            "fill": (f"Füllt „{what or 'das Feld'}“ aus", "type"),
            "read": ("Liest die Seite", "read"),
            "elements": ("Prüft die Bedienelemente", "read"),
            "tabs": ("Prüft die Tabs", "read"),
            "scroll": (f"Scrollt {DIRECTIONS.get(str(data.get('dir') or 'down'), '')}", "scroll"),
        }.get(name, (name, "dot"))

    async def _remote_tool(self, toolset: str, name: str, data: dict[str, Any]) -> tuple[bool, str]:
        self._remote_counter += 1
        block = BetaToolUseBlock(
            type="tool_use", id=f"toolu_remote_{self._remote_counter:05d}", name=name, input=data, toolset_name=toolset
        )
        described = ""
        target = data.get("target")
        if toolset == "browser" and isinstance(target, dict) and target.get("type") == "ref":
            described = await self.browser.describe_ref(str(target.get("ref")))
            described = _short(described.split(" ", 1)[1].strip('"') if " " in described else described, 50)
        label, icon = self._label(toolset, name, data, described)
        event = await self._emit({"type": "action", "tool": toolset, "name": name, "label": label, "icon": icon, "state": "running", "remote": True})
        toolset_obj = self.desktop if toolset == "computer" else self.browser
        try:
            result = dict(await toolset_obj.tool_result(block))
        except Exception as exc:
            log.exception("remote toolset call failed")
            result = {"is_error": True, "content": f"Die Aktion ist fehlgeschlagen: {type(exc).__name__}"}
        is_error = bool(result.get("is_error"))
        shot = self._save_images(result)
        text = self._compact_result(toolset, name, result)
        changes: dict[str, Any] = {"state": "error" if is_error else "done"}
        if shot:
            changes["shot"] = shot
        if is_error or name in ("read_page", "find", "get_page_text"):
            changes["detail"] = _short(text, 600)
        await self._update(event, **changes)
        return not is_error, text

    # -- direct desktop helpers for the user ------------------------------------------------------
    async def type_for_user(self, text: str) -> None:
        if not self.user_control:
            raise PermissionError("control")
        await self.desktop._xdo("type", "--delay", "15", "--", text)

    async def key_for_user(self, key: str) -> None:
        if not self.user_control:
            raise PermissionError("control")
        allowed = {"Return", "Tab", "Escape", "BackSpace", "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+l", "F5", "alt+Left"}
        if key not in allowed:
            raise ValueError("key")
        await self.desktop._xdo("key", key)


def ensure_dirs() -> None:
    for directory in (config.STATE_DIR, config.HOME_DIR, config.DOWNLOADS_DIR, config.UPLOADS_DIR):
        directory.mkdir(parents=True, exist_ok=True)
    if os.geteuid() == 0 and config.BASH_USER:
        try:
            import pwd

            entry = pwd.getpwnam(config.BASH_USER)
            for directory in (config.HOME_DIR, config.DOWNLOADS_DIR, config.UPLOADS_DIR):
                os.chown(directory, entry.pw_uid, entry.pw_gid)
        except (KeyError, OSError):
            pass
