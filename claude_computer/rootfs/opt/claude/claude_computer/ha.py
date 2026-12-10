"""Home Assistant connection through the Supervisor proxy: notifications, a status sensor and incoming events."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Awaitable, Callable

import aiohttp

log = logging.getLogger("claude.ha")

TASK_EVENT = "claude_computer_task"
ACTION_EVENT = "mobile_app_notification_action"
SENSOR = "sensor.claude_computer"

TaskHandler = Callable[[str, bool], Awaitable[None]]
ActionHandler = Callable[[str, str], Awaitable[None]]


class HomeAssistant:
    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        notify_service: str,
        on_task: TaskHandler,
        on_action: ActionHandler,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.notify_service = notify_service
        self.notify_services = [
            entry.strip().removeprefix("notify.") for entry in notify_service.split(",") if entry.strip()
        ]
        self.on_task = on_task
        self.on_action = on_action
        self.panel_path = "/hassio/ingress/" + os.environ.get("HOSTNAME", "claude-computer").replace("-", "_")
        self.connected = False
        self._session: aiohttp.ClientSession | None = None
        self._ws_task: asyncio.Task | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.token)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

    async def start(self) -> None:
        if not self.enabled:
            log.info("No Supervisor token: Home Assistant features are off.")
            return
        self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
        await self._load_slug()
        self._ws_task = asyncio.create_task(self._ws_loop(), name="ha-websocket")

    async def close(self) -> None:
        if self._ws_task:
            self._ws_task.cancel()
        if self._session:
            await self._session.close()

    async def _load_slug(self) -> None:
        try:
            async with self._session.get(f"{self.base_url}/addons/self/info", headers=self._headers()) as response:  # type: ignore[union-attr]
                if response.status == 200:
                    data = (await response.json()).get("data", {})
                    if data.get("slug"):
                        self.panel_path = f"/hassio/ingress/{data['slug']}"
        except Exception as exc:
            log.debug("addons/self/info failed: %s", exc)

    # -- REST -----------------------------------------------------------------
    async def _post(self, path: str, payload: dict[str, Any]) -> bool:
        if not self._session:
            return False
        try:
            async with self._session.post(f"{self.base_url}/core/api{path}", headers=self._headers(), json=payload) as response:
                if response.status >= 400:
                    body = await response.text()
                    log.warning("Home Assistant %s answered %s: %s", path, response.status, body[:200])
                    return False
                return True
        except Exception as exc:
            log.warning("Home Assistant %s failed: %s", path, exc)
            return False

    async def call_service(self, domain: str, service: str, data: dict[str, Any]) -> bool:
        return await self._post(f"/services/{domain}/{service}", data)

    async def notify(
        self,
        title: str,
        message: str,
        *,
        actions: list[dict[str, str]] | None = None,
        tag: str = "claude_computer",
        important: bool = False,
    ) -> bool:
        if not self.enabled:
            return False
        message = message.strip() or "…"
        if len(message) > 600:
            message = message[:597] + "…"
        if not self.notify_services:
            return await self.call_service(
                "persistent_notification",
                "create",
                {"title": title, "message": message, "notification_id": tag},
            )
        data: dict[str, Any] = {
            "tag": tag,
            "group": "claude_computer",
            "channel": "Claude",
            "clickAction": self.panel_path,
            "url": self.panel_path,
        }
        if important:
            data.update({"importance": "high", "priority": "high", "ttl": 0, "push": {"interruption-level": "time-sensitive"}})
        if actions:
            data["actions"] = actions
        ok = True
        for service in self.notify_services:
            ok = await self.call_service("notify", service, {"title": title, "message": message, "data": data}) and ok
        return ok

    async def clear_notification(self, tag: str = "claude_computer") -> None:
        if self.enabled and self.notify_services:
            for service in self.notify_services:
                await self.call_service("notify", service, {"message": "clear_notification", "data": {"tag": tag}})
        elif self.enabled:
            await self.call_service("persistent_notification", "dismiss", {"notification_id": tag})

    async def set_state(self, entity_id: str, state: str, attributes: dict[str, Any]) -> bool:
        if not self.enabled:
            return False
        return await self._post(f"/states/{entity_id}", {"state": state, "attributes": attributes})

    async def set_status(self, state: str, attributes: dict[str, Any]) -> None:
        if not self.enabled:
            return
        attrs = {"friendly_name": "Claude Computer", "icon": "mdi:robot-outline", **attributes}
        await self._post(f"/states/{SENSOR}", {"state": state, "attributes": attrs})

    # -- websocket ----------------------------------------------------------------
    async def _ws_loop(self) -> None:
        delay = 2.0
        url = self.base_url.replace("http://", "ws://").replace("https://", "wss://") + "/core/websocket"
        while True:
            try:
                async with self._session.ws_connect(url, heartbeat=30, max_msg_size=8 * 1024 * 1024) as ws:  # type: ignore[union-attr]
                    hello = await ws.receive_json(timeout=15)
                    if hello.get("type") == "auth_required":
                        await ws.send_json({"type": "auth", "access_token": self.token})
                        result = await ws.receive_json(timeout=15)
                        if result.get("type") != "auth_ok":
                            raise RuntimeError("Home Assistant refused the token")
                    await ws.send_json({"id": 1, "type": "subscribe_events", "event_type": TASK_EVENT})
                    await ws.send_json({"id": 2, "type": "subscribe_events", "event_type": ACTION_EVENT})
                    self.connected = True
                    delay = 2.0
                    log.info("Connected to the Home Assistant event bus.")
                    async for message in ws:
                        if message.type != aiohttp.WSMsgType.TEXT:
                            if message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                break
                            continue
                        try:
                            payload = json.loads(message.data)
                        except ValueError:
                            continue
                        if payload.get("type") == "event":
                            asyncio.create_task(self._dispatch(payload.get("event", {})))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Home Assistant event bus: %s (reconnecting in %.0fs)", exc, delay)
            self.connected = False
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _dispatch(self, event: dict[str, Any]) -> None:
        kind = event.get("event_type")
        data = event.get("data") or {}
        try:
            if kind == TASK_EVENT:
                text = str(data.get("task") or data.get("aufgabe") or data.get("text") or "").strip()
                if text:
                    new = bool(data.get("new_session", data.get("neu", True)))
                    await self.on_task(text, new)
            elif kind == ACTION_EVENT:
                action = str(data.get("action") or "")
                if action.startswith("CLAUDE_") or action == "REPLY":
                    await self.on_action(action, str(data.get("reply_text") or "").strip())
        except Exception:
            log.exception("Handling a Home Assistant event failed")
