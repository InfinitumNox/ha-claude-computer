# Claude Computer für Home Assistant

Eine Home-Assistant-App, mit der Claude einen eigenen Linux-Computer bedient: Browser, Desktop-Programme und Terminal. Du gibst Aufgaben im Chat, schaust in der Seitenleiste live zu und beantwortest Rückfragen auf dem Handy.

## Installation

1. In Home Assistant: **Einstellungen → Apps → App Store → ⋮ → Repositories**
2. Diese Adresse hinzufügen: `https://github.com/InfinitumNox/ha-claude-computer`
3. **Claude Computer** installieren, den API-Schlüssel in der Konfiguration eintragen und starten.

Unterstützt `aarch64` (zum Beispiel Raspberry Pi 4/5) und `amd64`. Details stehen in der [Dokumentation](claude_computer/DOCS.md).

## Aufbau

- Debian mit Xvfb, Openbox, tint2, x11vnc und Chromium
- Python-App (aiohttp) mit der Claude-API: Computer-Toolset per xdotool, Browser-Toolset per Playwright über die DevTools-Schnittstelle, Bash-Werkzeug, Rückfragen
- Weboberfläche mit noVNC über Home-Assistant-Ingress

noVNC liegt unter `claude_computer/rootfs/opt/claude/web/novnc` und steht unter der MPL 2.0 (siehe dortige LICENSE.txt).
