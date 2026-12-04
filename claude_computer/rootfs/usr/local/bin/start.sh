#!/usr/bin/env bash
# Entry point: prepares persistent folders, hides the Supervisor token from the desktop user and starts all services.
set -euo pipefail

log() { echo "[claude-computer] $*"; }

option() {
  python3 - "$1" "$2" <<'EOF'
import json, sys
try:
    data = json.load(open("/data/options.json"))
except Exception:
    data = {}
print(data.get(sys.argv[1], sys.argv[2]))
EOF
}

RES="$(option screen_resolution 1280x800)"
case "$RES" in
  [0-9]*x[0-9]*) ;;
  *) RES=1280x800 ;;
esac
export SCREEN_WIDTH="${RES%x*}"
export SCREEN_HEIGHT="${RES#*x}"

# The app reads the Supervisor token from a root-only file. Nothing the desktop user runs
# (browser, shell) gets it in its environment.
mkdir -p /run/claude
chmod 700 /run/claude
if [ -n "${SUPERVISOR_TOKEN:-}" ]; then
  (umask 077 && printf '%s' "$SUPERVISOR_TOKEN" > /run/claude/supervisor_token)
fi
unset SUPERVISOR_TOKEN HASSIO_TOKEN || true

# Persistent folders
mkdir -p /data/state /data/home/Downloads /data/home/Uploads /data/home/.config /data/home/.cache
chmod 711 /data
chmod 700 /data/state
if [ -f /data/options.json ]; then chmod 600 /data/options.json; fi
chown claude:claude /data/home /data/home/Downloads /data/home/Uploads /data/home/.config /data/home/.cache
if [ -d /data/home/.browser-profile ] && [ "$(stat -c %U /data/home/.browser-profile)" != "claude" ]; then
  chown -R claude:claude /data/home/.browser-profile
fi
if [ -d /share ]; then
  mkdir -p /share/claude_computer
  chown claude:claude /share/claude_computer
  ln -sfn /share/claude_computer /data/home/Austausch
fi

rm -f /tmp/.X1-lock /tmp/.X11-unix/X1
mkdir -p /tmp/.X11-unix
chmod 1777 /tmp/.X11-unix

# Speicherschutz: Budget fuer den Desktop (Chromium, Programme) aus der Option ram_limit_mb.
# Die Speicherwache beendet ab 80 % davon den groessten Tab, ab 100 % das groesste Programm,
# und greift ausserdem ein, sobald dem ganzen System der Speicher ausgeht.
RAM_LIMIT="$(option ram_limit_mb 1800)"
case "$RAM_LIMIT" in ''|*[!0-9]*) RAM_LIMIT=1800 ;; esac
export SW_VM_STUFE2_MB="$RAM_LIMIT"
export SW_VM_STUFE1_MB="$(( RAM_LIMIT * 8 / 10 ))"
# Harte Grenze fuer den ganzen Container, wo der Kernel sie zulaesst (cgroup v2 beschreibbar).
# Unter Home Assistant OS ist /sys/fs/cgroup meist schreibgeschuetzt, dann bleibt es bei der Wache.
CG_MAX=$(( RAM_LIMIT + 700 ))
if [ -w /sys/fs/cgroup/memory.max ]; then
  echo "$(( CG_MAX * 1024 * 1024 ))" > /sys/fs/cgroup/memory.max 2>/dev/null \
    && echo "$(( (CG_MAX - 200) * 1024 * 1024 ))" > /sys/fs/cgroup/memory.high 2>/dev/null \
    && log "cgroup memory limit ${CG_MAX} MB" || true
fi
if [ -w /sys/fs/cgroup/cpu.max ]; then
  echo "200000 100000" > /sys/fs/cgroup/cpu.max 2>/dev/null && log "cgroup cpu limit 2 cores" || true
fi
# Der Kernel soll bei Speichermangel zuerst diesen Container treffen, nie Home Assistant
echo 500 > /proc/self/oom_score_adj 2>/dev/null || true

log "Desktop ${SCREEN_WIDTH}x${SCREEN_HEIGHT}, RAM-Budget ${RAM_LIMIT} MB, starting services"
exec /usr/bin/supervisord -n -c /etc/supervisor/claude.conf
