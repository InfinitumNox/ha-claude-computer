#!/usr/bin/env bash
# Waits until the X display answers, then runs the given command.
for _ in $(seq 1 300); do
  if [ -S /tmp/.X11-unix/X1 ] && xset -display :1 q >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done
exec "$@"
