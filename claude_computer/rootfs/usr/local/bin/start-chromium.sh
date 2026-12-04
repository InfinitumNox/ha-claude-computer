#!/usr/bin/env bash
# Starts the desktop's Chromium. Its flags (own profile, DevTools port for the agent) come from /etc/chromium.d/claude,
# so a browser opened from the taskbar or menu uses the same profile.
PROFILE="${HOME}/.browser-profile"
mkdir -p "$PROFILE" "${HOME}/Downloads"
rm -f "$PROFILE/SingletonLock" "$PROFILE/SingletonSocket" "$PROFILE/SingletonCookie"
if [ -f "$PROFILE/Default/Preferences" ]; then
  sed -i -e 's/"exit_type":"Crashed"/"exit_type":"Normal"/' -e 's/"exited_cleanly":false/"exited_cleanly":true/' \
    "$PROFILE/Default/Preferences" 2>/dev/null || true
fi
# Niedrigere CPU-Prioritaet: Home Assistant hat immer Vorrang
exec nice -n 10 /usr/bin/chromium --start-maximized
