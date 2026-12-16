#!/usr/bin/env bash
# Launch any command strictly inside the isolated Agent Principal Realm (P_A).
# Enforces:
#   - UID/GID = agent (1002)
#   - Isolated PID & IPC namespaces (--unshare-pid --unshare-ipc)
#   - /home/human hidden completely (--tmpfs /home + bind only /home/agent)
#   - /etc/postagi/secrets masked (Agent cannot read raw LLM API keys)
#   - /run/postagi/human hidden (Agent cannot connect to V_H Wayland compositor)
#   - /workspace bound to P_A's FUSE CoW branch (Base(E_k) + Delta_A)
#   - Isolated /tmp & private D-Bus session bus (zero Chrome/app singleton collisions)
set -euo pipefail

AGENT_HOME="/home/agent"
AGENT_RUN="/run/postagi/agent"
AGENT_WS="/var/lib/postagi/mnt/agent"

exec bwrap \
  --unshare-pid \
  --unshare-ipc \
  --die-with-parent \
  --ro-bind /usr /usr \
  --ro-bind /lib /lib \
  --ro-bind /lib64 /lib64 \
  --ro-bind /bin /bin \
  --ro-bind /sbin /sbin \
  --ro-bind /etc /etc \
  --ro-bind /opt/postagi /opt/postagi \
  --tmpfs /etc/postagi/secrets \
  --tmpfs /home \
  --bind "$AGENT_HOME" "$AGENT_HOME" \
  --tmpfs /run \
  --dir /run/postagi \
  --bind "$AGENT_RUN" "$AGENT_RUN" \
  --tmpfs /tmp \
  --tmpfs /var \
  --dir /var/tmp \
  --bind "$AGENT_WS" /workspace \
  --proc /proc \
  --dev /dev \
  --dev-bind /dev/shm /dev/shm \
  --chdir /workspace \
  --setenv HOME "$AGENT_HOME" \
  --setenv USER "agent" \
  --setenv LOGNAME "agent" \
  --setenv XDG_RUNTIME_DIR "$AGENT_RUN" \
  --setenv XDG_CONFIG_HOME "$AGENT_HOME/.config" \
  --setenv XDG_DATA_HOME "$AGENT_HOME/.local/share" \
  --setenv XDG_CACHE_HOME "$AGENT_HOME/.cache" \
  --setenv WAYLAND_DISPLAY "wayland-agent" \
  --setenv DBUS_SESSION_BUS_ADDRESS "unix:path=$AGENT_RUN/bus" \
  --setenv MOZ_ENABLE_WAYLAND "1" \
  --setenv ELECTRON_OZONE_PLATFORM_HINT "wayland" \
  --setenv POSTAGI_PRINCIPAL "agent" \
  -- "$@"
