#!/usr/bin/env bash
# Wallpaper, no screen blanking, and the taskbar.
xset s off -dpms s noblank 2>/dev/null || true
hsetroot -add "#2a2f3b" -add "#101217" -gradient 180 2>/dev/null || xsetroot -solid "#14171d" 2>/dev/null || true
exec tint2 -c /etc/xdg/tint2/claude.tint2rc
