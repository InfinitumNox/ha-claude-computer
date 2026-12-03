#!/usr/bin/env bash
# Waits until the X display is up, then runs the given command.
for _ in $(seq 1 150); do
  [ -S /tmp/.X11-unix/X1 ] && break
  sleep 0.1
done
exec "$@"
