"""Sessions, screenshots and cost bookkeeping on disk."""

from __future__ import annotations

import copy
import json
import os
import secrets
import shutil
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

MAX_SESSIONS = 40
MAX_SHOTS_PER_SESSION = 60
IMAGE_NOTE = "[Älterer Screenshot entfernt]"


def _now() -> float:
    return time.time()


@dataclass
class Session:
    id: str
    title: str = "Neue Aufgabe"
    created: float = field(default_factory=_now)
    updated: float = field(default_factory=_now)
    model: str = ""
    cost: float = 0.0
    steps: int = 0
    events: list[dict[str, Any]] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)
    next_event_id: int = 1
    shot_count: int = 0

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "created": self.created,
            "updated": self.updated,
            "model": self.model,
            "cost": round(self.cost, 4),
            "steps": self.steps,
            "events": len(self.events),
        }


def strip_images(messages: list[dict[str, Any]], keep_last: int) -> list[dict[str, Any]]:
    """Copy of `messages` where all but the newest `keep_last` images became a short note."""
    result = copy.deepcopy(messages)
    images: list[tuple[list, int]] = []

    def collect(blocks: list) -> None:
        for index, block in enumerate(blocks):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "image":
                images.append((blocks, index))
            elif block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                collect(block["content"])

    for message in result:
        content = message.get("content")
        if isinstance(content, list):
            collect(content)
    drop = images[: max(0, len(images) - keep_last)]
    for blocks, index in drop:
        blocks[index] = {"type": "text", "text": IMAGE_NOTE}
    return result


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.sessions_dir = root / "sessions"
        self.shots_dir = root / "shots"
        self.state_file = root / "state.json"
        for directory in (self.root, self.sessions_dir, self.shots_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.state = self._read_json(self.state_file) or {}

    # -- generic helpers -------------------------------------------------
    @staticmethod
    def _read_json(path: Path) -> Any:
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return None

    @staticmethod
    def _write_json(path: Path, data: Any) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False))
        os.replace(tmp, path)

    def _save_state(self) -> None:
        self._write_json(self.state_file, self.state)

    # -- sessions ----------------------------------------------------------
    def new_session(self, model: str) -> Session:
        session_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        session = Session(id=session_id, model=model)
        self.state["current"] = session_id
        self._save_state()
        self.save(session)
        self.prune()
        return session

    def current_id(self) -> str | None:
        return self.state.get("current")

    def set_current(self, session_id: str) -> None:
        self.state["current"] = session_id
        self._save_state()

    def _session_path(self, session_id: str) -> Path | None:
        if not session_id or any(ch in session_id for ch in "/\\.") or len(session_id) > 64:
            return None
        return self.sessions_dir / f"{session_id}.json"

    def load(self, session_id: str | None) -> Session | None:
        path = self._session_path(session_id or "")
        if path is None:
            return None
        data = self._read_json(path)
        if not isinstance(data, dict):
            return None
        known = {key: data[key] for key in Session.__dataclass_fields__ if key in data}
        try:
            return Session(**known)
        except TypeError:
            return None

    def save(self, session: Session, with_messages: bool = True) -> None:
        path = self._session_path(session.id)
        if path is None:
            return
        session.updated = _now()
        data = asdict(session)
        if with_messages:
            data["messages"] = strip_images(session.messages, keep_last=2)
        else:
            previous = self._read_json(path)
            data["messages"] = previous.get("messages", []) if isinstance(previous, dict) else []
        self._write_json(path, data)

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        items = []
        for path in sorted(self.sessions_dir.glob("*.json"), reverse=True)[:limit]:
            data = self._read_json(path)
            if not isinstance(data, dict):
                continue
            items.append(
                {
                    "id": data.get("id"),
                    "title": data.get("title", ""),
                    "created": data.get("created", 0),
                    "updated": data.get("updated", 0),
                    "model": data.get("model", ""),
                    "cost": round(float(data.get("cost", 0.0)), 4),
                    "steps": data.get("steps", 0),
                }
            )
        items.sort(key=lambda item: item.get("updated", 0), reverse=True)
        return items

    def delete(self, session_id: str) -> None:
        path = self._session_path(session_id)
        if path is not None:
            path.unlink(missing_ok=True)
            shutil.rmtree(self.shots_dir / session_id, ignore_errors=True)

    def prune(self) -> None:
        paths = sorted(self.sessions_dir.glob("*.json"))
        current = self.current_id()
        excess = len(paths) - MAX_SESSIONS
        for path in paths:
            if excess <= 0:
                break
            if path.stem == current:
                continue
            self.delete(path.stem)
            excess -= 1

    # -- screenshots ---------------------------------------------------------
    def save_shot(self, session: Session, jpeg: bytes) -> str:
        directory = self.shots_dir / session.id
        directory.mkdir(parents=True, exist_ok=True)
        session.shot_count += 1
        name = f"{session.shot_count:04d}.jpg"
        (directory / name).write_bytes(jpeg)
        files = sorted(directory.glob("*.jpg"))
        for old in files[: max(0, len(files) - MAX_SHOTS_PER_SESSION)]:
            old.unlink(missing_ok=True)
        return f"{session.id}/{name}"

    def shot_path(self, shot_id: str) -> Path | None:
        parts = shot_id.split("/")
        if len(parts) != 2 or not parts[1].endswith(".jpg"):
            return None
        if any(part in ("", ".", "..") or "\\" in part for part in parts):
            return None
        path = self.shots_dir / parts[0] / parts[1]
        return path if path.is_file() else None

    # -- camera token --------------------------------------------------------------
    def cam_token(self) -> str:
        path = self.root / "cam_token"
        try:
            token = path.read_text().strip()
            if len(token) >= 24:
                return token
        except OSError:
            pass
        token = secrets.token_urlsafe(24)
        path.write_text(token)
        os.chmod(path, 0o600)
        return token

    # -- costs -----------------------------------------------------------------
    def add_cost(self, amount: float) -> float:
        today = datetime.now().strftime("%Y-%m-%d")
        costs = self.state.setdefault("costs", {})
        costs[today] = round(costs.get(today, 0.0) + amount, 6)
        # keep 60 days
        for day in sorted(costs)[:-60]:
            costs.pop(day, None)
        self._save_state()
        return costs[today]

    def cost_today(self) -> float:
        today = datetime.now().strftime("%Y-%m-%d")
        return float(self.state.get("costs", {}).get(today, 0.0))

    def cost_month(self) -> float:
        month = datetime.now().strftime("%Y-%m")
        return float(sum(v for k, v in self.state.get("costs", {}).items() if k.startswith(month)))
