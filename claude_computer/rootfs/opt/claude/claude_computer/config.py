"""Settings, paths and constants for Claude Computer."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

VERSION = "1.2.0"

DATA = Path(os.environ.get("CC_DATA", "/data"))
STATE_DIR = Path(os.environ.get("CC_STATE", str(DATA / "state")))
HOME_DIR = Path(os.environ.get("CC_HOME", str(DATA / "home")))
SHARE_DIR = Path(os.environ.get("CC_SHARE", "/share/claude_computer"))
WEB_DIR = Path(os.environ.get("CC_WEB", "/opt/claude/web"))
DOWNLOADS_DIR = HOME_DIR / "Downloads"
UPLOADS_DIR = HOME_DIR / "Uploads"

DISPLAY = os.environ.get("DISPLAY", ":1")
CDP_URL = os.environ.get("CC_CDP_URL", "http://127.0.0.1:9222")
VNC_HOST = os.environ.get("CC_VNC_HOST", "127.0.0.1")
VNC_PORT = int(os.environ.get("CC_VNC_PORT", "5900"))
PORT = int(os.environ.get("CC_PORT", "8099"))

# Only the Home Assistant ingress proxy may talk to the app. Everything else on the
# container network (other apps, the agent's own shell) is refused.
ALLOWED_REMOTES = {"172.30.32.2"} | {
    entry.strip() for entry in os.environ.get("CC_ALLOW", "").split(",") if entry.strip()
}

SUPERVISOR_URL = os.environ.get("CC_SUPERVISOR_URL", "http://supervisor")
TOKEN_FILE = Path(os.environ.get("CC_TOKEN_FILE", "/run/claude/supervisor_token"))

# User the agent's shell runs as. Empty means "same user as the app" (local tests).
BASH_USER = os.environ.get("CC_BASH_USER", "claude")

API_VERSION = "2026-10-21"

MODELS: dict[str, dict] = {
    "claude-sonnet-5-5": {"label": "Sonnet 5.5", "price": (2.0, 2.5, 0.10, 10.0)},
    "claude-opus-5-5": {"label": "Opus 5.5", "price": (4.0, 5.0, 0.20, 20.0)},
    "claude-haiku-5-5": {"label": "Haiku 5.5", "price": (0.10, 0.125, 0.01, 0.50)},
}
# Haiku 5.5 costs more once a single request's prompt exceeds 100,000 tokens.
HAIKU_LONG_PRICE = (0.50, 0.625, 0.05, 2.50)

EFFORTS = ("low", "medium", "high", "xhigh")

# Screenshots kept in the conversation sent to the API. Older ones are replaced by a
# short note, in chunks, so the prompt cache survives most turns.
IMAGES_KEEP_MAX = 12
IMAGES_KEEP_AFTER_PRUNE = 6


def supervisor_token() -> str:
    try:
        return TOKEN_FILE.read_text().strip()
    except OSError:
        return os.environ.get("SUPERVISOR_TOKEN", "").strip()


@dataclass
class Options:
    api_key: str = ""
    model: str = "claude-sonnet-5-5"
    effort: str = "medium"
    notify_service: str = ""
    screen_width: int = 1280
    screen_height: int = 800
    max_steps: int = 80
    max_cost_usd: float = 2.0
    allow_local_network: bool = False
    show_thinking: bool = True

    @property
    def model_label(self) -> str:
        return MODELS.get(self.model, {}).get("label", self.model)


def load_options() -> Options:
    raw: dict = {}
    try:
        raw = json.loads((DATA / "options.json").read_text())
    except (OSError, ValueError):
        raw = {}
    opts = Options()
    opts.api_key = str(raw.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")).strip()
    model = str(raw.get("model") or opts.model)
    opts.model = model if model in MODELS else opts.model
    effort = str(raw.get("effort") or opts.effort)
    opts.effort = effort if effort in EFFORTS else opts.effort
    services = [entry.strip().removeprefix("notify.") for entry in str(raw.get("notify_service") or "").split(",")]
    opts.notify_service = ", ".join(entry for entry in services if entry)
    resolution = str(raw.get("screen_resolution") or "1280x800")
    try:
        width, height = (int(part) for part in resolution.lower().split("x", 1))
        opts.screen_width, opts.screen_height = width, height
    except ValueError:
        pass
    try:
        opts.max_steps = max(5, int(raw.get("max_steps", opts.max_steps)))
    except (TypeError, ValueError):
        pass
    try:
        opts.max_cost_usd = max(0.1, float(raw.get("max_cost_usd", opts.max_cost_usd)))
    except (TypeError, ValueError):
        pass
    opts.allow_local_network = bool(raw.get("allow_local_network", False))
    opts.show_thinking = bool(raw.get("show_thinking", True))
    return opts


def price_for(model: str, prompt_tokens: int) -> tuple[float, float, float, float]:
    if model == "claude-haiku-5-5" and prompt_tokens > 100_000:
        return HAIKU_LONG_PRICE
    return MODELS.get(model, MODELS["claude-sonnet-5-5"])["price"]
