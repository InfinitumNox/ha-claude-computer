FROM debian:trixie-slim

ARG BUILD_ARCH=amd64
ARG BUILD_VERSION=1.0.0

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# Desktop, browser and tools
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl jq unzip procps tini supervisor locales tzdata \
      xvfb x11vnc xauth x11-xserver-utils xdotool xclip dbus-x11 \
      openbox tint2 hsetroot adwaita-icon-theme \
      chromium chromium-l10n \
      lxterminal mousepad pcmanfm \
      fonts-dejavu-core fonts-liberation fonts-noto-color-emoji \
      python3 python3-venv \
 && sed -i -e 's/^# *de_DE.UTF-8 UTF-8/de_DE.UTF-8 UTF-8/' -e 's/^# *en_US.UTF-8 UTF-8/en_US.UTF-8 UTF-8/' /etc/locale.gen \
 && locale-gen \
 && rm -rf /var/lib/apt/lists/*

ENV LANG=de_DE.UTF-8 \
    LANGUAGE=de_DE:de \
    LC_ALL=de_DE.UTF-8

# Python environment for the agent
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install -r /tmp/requirements.txt \
 && rm -f /tmp/requirements.txt

# Unprivileged desktop user; its home lives in /data so logins and files persist
RUN useradd --uid 1000 --user-group --home-dir /data/home --no-create-home --shell /bin/bash claude

COPY rootfs /
RUN chmod 755 /usr/local/bin/*.sh /usr/local/bin/speicherwache \
 && /opt/venv/bin/python -m compileall -q /opt/claude

LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.type="addon" \
      io.hass.arch="${BUILD_ARCH}"

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/usr/local/bin/start.sh"]
