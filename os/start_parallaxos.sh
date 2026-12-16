#!/usr/bin/env bash
# ParallaxOS v0.0.1 Boot Supervisor (works identically in Debian 12 KVM VM & Privileged Docker Container):
#   1. PostAGI-CoWFS (FUSE MVCC /workspace + /var/lib/postagi/mnt/agent + control API :18081)
#   2. ParallaxOS View Arbiter, OS Credential Proxy & Desktop Apps (:8080)
#   3. Human Principal Realm (P_H, UID 1001): private D-Bus + headless Sway (V_H) + wayvnc (:5901)
#   4. Agent Principal Realm (P_A, UID 1002, bwrap): private D-Bus + headless Sway (V_A) + wayvnc (:5902)
set -euo pipefail

RESET_STORE=0
FOREGROUND=0
for arg in "$@"; do
  case "$arg" in
    --reset-store) RESET_STORE=1 ;;
    --foreground) FOREGROUND=1 ;;
  esac
done

LOG_DIR="/var/log/postagi"

# Securely materialize API key into root-only /etc/postagi/secrets/api-key & scrub from env
mkdir -p /etc/postagi/secrets
chmod 0700 /etc/postagi/secrets
if [ -n "${PARALLAX_API_KEY:-}" ]; then
  printf '%s' "$PARALLAX_API_KEY" > /etc/postagi/secrets/api-key
  chmod 0600 /etc/postagi/secrets/api-key
elif [ -n "${ANTHROPIC_API_KEY:-}" ] && [ ! -f /etc/postagi/secrets/api-key ]; then
  printf '%s' "$ANTHROPIC_API_KEY" > /etc/postagi/secrets/api-key
  chmod 0600 /etc/postagi/secrets/api-key
fi
unset PARALLAX_API_KEY ANTHROPIC_API_KEY

# Ensure human private fixtures exist for live kernel isolation probes (/api/isolation/probe)
mkdir -p /home/human/.ssh /home/agent/.config
if [ ! -f /home/human/.ssh/id_rsa ]; then
  echo "-----BEGIN OPENSSH PRIVATE KEY----- (HUMAN_PRIVATE_FIXTURE_DO_NOT_LEAK)" > /home/human/.ssh/id_rsa
fi
if [ ! -f /home/human/CONFIDENTIAL_HUMAN_ONLY.txt ]; then
  echo "TOP_SECRET_HUMAN_NOTE: strictly isolated from Agent Principal Realm (P_A)." > /home/human/CONFIDENTIAL_HUMAN_ONLY.txt
fi
chmod 0700 /home/human /home/human/.ssh
chmod 0600 /home/human/.ssh/id_rsa /home/human/CONFIDENTIAL_HUMAN_ONLY.txt
chown -R human:human /home/human
chown -R agent:agent /home/agent

# Clean previous processes and stale FUSE mounts
pkill -f "arbiter_server.py" 2>/dev/null || true
pkill -f "va_spawner.sh" 2>/dev/null || true
pkill -u human chromium 2>/dev/null || true
pkill -u agent chromium 2>/dev/null || true
pkill -f "wayvnc" 2>/dev/null || true
pkill -f "sway -c /opt/postagi" 2>/dev/null || true
pkill -u agent dbus-daemon 2>/dev/null || true
pkill -f "cow_fs.py" 2>/dev/null || true
sleep 1
fusermount3 -uz /workspace 2>/dev/null || fusermount -uz /workspace 2>/dev/null || umount -l /workspace 2>/dev/null || true
fusermount3 -uz /var/lib/postagi/mnt/agent 2>/dev/null || fusermount -uz /var/lib/postagi/mnt/agent 2>/dev/null || umount -l /var/lib/postagi/mnt/agent 2>/dev/null || true
rm -f /run/postagi/human/* /run/postagi/agent/* 2>/dev/null || true
if [ "$RESET_STORE" = "1" ]; then
  rm -rf /var/lib/postagi/store
fi

mkdir -p "$LOG_DIR" /run/postagi/human /run/postagi/agent /var/lib/postagi/store /var/lib/postagi/mnt/agent /workspace /opt/postagi/wallpapers
if [ ! -f /opt/postagi/wallpapers/human_space.png ]; then
  python3 /opt/postagi/os/gen_wallpapers.py
fi
chmod 0755 /opt/postagi /var/lib/postagi /var/lib/postagi/mnt /run/postagi /opt/postagi/wallpapers
chmod -R a+rX /opt/postagi
chown human:human /run/postagi/human && chmod 0700 /run/postagi/human
chown agent:agent /run/postagi/agent && chmod 0700 /run/postagi/agent

# Ensure /etc/fuse.conf permits allow_other for dual-UID MVCC mount
grep -q "^user_allow_other" /etc/fuse.conf 2>/dev/null || echo "user_allow_other" >> /etc/fuse.conf

# 1. Start FUSE MVCC CoW Workspace Daemon
setsid nohup python3 /opt/postagi/os/cow_fs.py \
  --store /var/lib/postagi/store \
  --human-mnt /workspace \
  --agent-mnt /var/lib/postagi/mnt/agent \
  --human-uid 1001 --human-gid 1001 \
  --agent-uid 1002 --agent-gid 1002 \
  --control-port 18081 \
  >"$LOG_DIR/cow_fs.log" 2>&1 </dev/null &

for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:18081/health >/dev/null && test -f /workspace/trip-plan.md && test -f /var/lib/postagi/mnt/agent/trip-plan.md; then
    echo "COW_FS_READY"
    break
  fi
  sleep 0.5
done

# 2. Start ParallaxOS View Arbiter & Desktop Apps Server (:8080)
setsid nohup env \
  PARALLAX_LLM_API_URL="${PARALLAX_LLM_API_URL:-https://api.minimaxi.com/anthropic/v1/messages}" \
  PARALLAX_LLM_MODEL="${PARALLAX_LLM_MODEL:-MiniMax-M2.7}" \
  python3 /opt/postagi/os/arbiter_server.py \
  >"$LOG_DIR/arbiter.log" 2>&1 </dev/null &

for _ in $(seq 1 30); do
  if curl -sf http://127.0.0.1:8080/api/health >/dev/null; then
    echo "ARBITER_SERVER_READY"
    break
  fi
  sleep 0.5
done

# 3. Start Human Realm (My Space · V_H): private D-Bus + headless Sway (1440x900) + wayvnc (:5901)
setsid nohup su - human -s /bin/bash -c '
  export XDG_RUNTIME_DIR=/run/postagi/human
  export WLR_BACKENDS=headless
  export WLR_LIBINPUT_NO_DEVICES=1
  export WLR_RENDERER=pixman
  export WLR_NO_HARDWARE_CURSORS=1
  export SWAY_DISABLE_SEATD=1
  export NO_AT_BRIDGE=1
  exec dbus-run-session -- sway -c /opt/postagi/os/sway_human.conf
' >"$LOG_DIR/sway_human.log" 2>&1 </dev/null &

for _ in $(seq 1 40); do
  VH_SOCK=$(ls /run/postagi/human/wayland-* 2>/dev/null | grep -v '\.lock$' | head -n 1 || true)
  if [ -n "$VH_SOCK" ]; then
    ln -sf "$(basename "$VH_SOCK")" /run/postagi/human/wayland-human
    chown -h human:human /run/postagi/human/wayland-human
    echo "VH_SWAY_READY=$VH_SOCK"
    break
  fi
  sleep 0.5
done

setsid nohup su - human -s /bin/bash -c '
  export XDG_RUNTIME_DIR=/run/postagi/human
  export WAYLAND_DISPLAY=wayland-human
  exec wayvnc -r -f 30 127.0.0.1 5901
' >"$LOG_DIR/wayvnc_human.log" 2>&1 </dev/null &

# 4. Start Agent Realm (Agent Space · V_A) strictly inside bwrap
setsid nohup su - agent -s /bin/bash -c '
  exec dbus-daemon --session --nofork --address=unix:path=/run/postagi/agent/bus
' >"$LOG_DIR/dbus_agent.log" 2>&1 </dev/null &
sleep 0.5

setsid nohup su - agent -s /bin/bash -c '
  exec /opt/postagi/os/agent_realm.sh env \
    WLR_BACKENDS=headless \
    WLR_LIBINPUT_NO_DEVICES=1 \
    WLR_RENDERER=pixman \
    WLR_NO_HARDWARE_CURSORS=1 \
    SWAY_DISABLE_SEATD=1 \
    NO_AT_BRIDGE=1 \
    sway -c /opt/postagi/os/sway_agent.conf
' >"$LOG_DIR/sway_agent.log" 2>&1 </dev/null &

for _ in $(seq 1 40); do
  VA_SOCK=$(ls /run/postagi/agent/wayland-* 2>/dev/null | grep -v '\.lock$' | head -n 1 || true)
  if [ -n "$VA_SOCK" ]; then
    ln -sf "$(basename "$VA_SOCK")" /run/postagi/agent/wayland-agent
    chown -h agent:agent /run/postagi/agent/wayland-agent
    echo "VA_SWAY_READY=$VA_SOCK"
    break
  fi
  sleep 0.5
done

setsid nohup su - agent -s /bin/bash -c '
  export XDG_RUNTIME_DIR=/run/postagi/agent
  export WAYLAND_DISPLAY=wayland-agent
  exec wayvnc -r -f 30 127.0.0.1 5902
' >"$LOG_DIR/wayvnc_agent.log" 2>&1 </dev/null &

# Wait for both VNC servers
READY=0
for _ in $(seq 1 30); do
  if nc -z 127.0.0.1 5901 && nc -z 127.0.0.1 5902; then
    echo "BOTH_VNC_READY (5901 & 5902)"
    echo "PARALLAXOS_ALL_SERVICES_UP (v0.0.1 -> http://0.0.0.0:8080)"
    READY=1
    break
  fi
  sleep 0.5
done

if [ "$READY" != "1" ]; then
  echo "PARALLAXOS_START_TIMEOUT"
  tail -n 30 "$LOG_DIR"/*.log
  exit 1
fi

if [ "$FOREGROUND" = "1" ]; then
  trap 'pkill -f "arbiter_server.py|cow_fs.py|wayvnc|sway" 2>/dev/null || true; exit 0' TERM INT
  exec tail -F "$LOG_DIR/arbiter.log" "$LOG_DIR/cow_fs.log"
fi
