"""Pi-Sperre: nur eine Aufgabe (ein Chat-Thread) steuert den Desktop über /api/remote zur selben Zeit.

Am 6.12.2026 hingen die Klicks zweier Aufgaben in derselben Warteschlange, ein Schließen-Klick kam nie an.
Jetzt nennt jede Aufgabe ihren Namen ("owner"). Eine zweite Aufgabe bekommt sofort "belegt" zurück,
statt sich hinten anzustellen. Die Sperre fällt nach 15 Minuten ohne Aktion von selbst.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

log = logging.getLogger("claude.sperre")

STATUS_FILE = "/share/claude_computer/belegt.json"
IDLE_SECONDS = 15 * 60


def _uhrzeit(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


class RemoteLease:
    def __init__(self, path: str = STATUS_FILE, idle: float = IDLE_SECONDS) -> None:
        self.path = path
        self.idle = idle
        self.owner = ""
        self.since = 0.0
        self.last = 0.0

    def _expire(self) -> None:
        if self.owner and time.time() - self.last > self.idle:
            log.info("Sperre von %s abgelaufen", self.owner)
            self.owner = ""
            self._write()

    def holder(self) -> str:
        self._expire()
        return self.owner

    def busy_text(self, prefix: str = "Belegt") -> str:
        minutes = int((time.time() - self.last) // 60)
        return (f"{prefix}: Der Pi wird gerade von „{self.owner}“ gesteuert (seit {_uhrzeit(self.since)}, "
                f"letzte Aktion vor {minutes} min). Nichts wurde ausgeführt. Nicht in die Warteschlange stellen, "
                "später erneut versuchen (z. B. per Erinnerung). Übernehmen nur nach Rückfrage, mit \"force\": true.")

    def check(self, owner: str, force: bool = False) -> str | None:
        """None, wenn `owner` jetzt steuern darf, sonst der Text für die Antwort."""
        self._expire()
        if not self.owner or force or (owner and owner == self.owner):
            return None
        if not owner:
            return self.busy_text() + ' Bitte im Body "owner": "<Name der Aufgabe>" mitschicken.'
        return self.busy_text()

    def touch(self, owner: str, force: bool = False) -> None:
        """Merkt die Aktion; ohne Namen wird keine Sperre gesetzt (alte Aufrufe laufen wie bisher)."""
        if not owner:
            return
        now = time.time()
        if owner != self.owner:
            if self.owner and force:
                log.warning("Sperre von %s an %s übergeben (force)", self.owner, owner)
            self.owner = owner
            self.since = now
        self.last = now
        self._write()

    def release(self, owner: str, force: bool = False) -> str:
        self._expire()
        if not self.owner:
            return "Der Pi war nicht belegt."
        if owner != self.owner and not force:
            return self.busy_text("Nicht freigegeben")
        self.owner = ""
        self._write()
        return "Pi freigegeben."

    def info(self) -> dict[str, Any]:
        self._expire()
        if not self.owner:
            return {"belegt_von": None}
        return {
            "belegt_von": self.owner,
            "seit": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.since)),
            "letzte_aktion": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.last)),
        }

    def _write(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as handle:
                json.dump(self.info(), handle, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as exc:
            log.warning("belegt.json nicht geschrieben: %s", exc)
