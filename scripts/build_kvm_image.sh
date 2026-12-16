#!/usr/bin/env bash
# Boot ParallaxOS v0.0.1 inside a lightweight Debian 12 Minimal QEMU-KVM virtual machine.
# Requires: qemu-system-x86_64, qemu-img, cloud-image-utils (cloud-localds), /dev/kvm.
set -euo pipefail

WORK_DIR="${PARALLAX_KVM_DIR:-./.kvm-build}"
BASE_IMG="${DEBIAN_CLOUD_QCOW2:-$WORK_DIR/debian-12-genericcloud-amd64.qcow2}"
VM_DISK="$WORK_DIR/parallaxos-v0.0.1.qcow2"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$WORK_DIR"
if [ ! -f "$BASE_IMG" ]; then
  echo "[1/4] Downloading official Debian 12 GenericCloud qcow2..."
  curl -L -o "$BASE_IMG" https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-genericcloud-amd64.qcow2
fi

if [ ! -f "$VM_DISK" ]; then
  echo "[2/4] Creating 16G CoW VM disk..."
  qemu-img create -f qcow2 -F qcow2 -b "$(realpath "$BASE_IMG")" "$VM_DISK" 16G
fi

if [ ! -f "$WORK_DIR/id_ed25519" ]; then
  ssh-keygen -t ed25519 -N "" -f "$WORK_DIR/id_ed25519" >/dev/null
fi
PUBKEY="$(cat "$WORK_DIR/id_ed25519.pub")"

cat > "$WORK_DIR/meta-data" <<EOF
instance-id: parallaxos-v001
local-hostname: parallaxos
EOF

cat > "$WORK_DIR/user-data" <<EOF
#cloud-config
users:
  - name: root
    ssh_authorized_keys:
      - ${PUBKEY}
  - name: human
    uid: "1001"
    shell: /bin/bash
  - name: agent
    uid: "1002"
    shell: /bin/bash
chpasswd:
  expire: false
ssh_pwauth: false
EOF

cloud-localds "$WORK_DIR/cidata.iso" "$WORK_DIR/user-data" "$WORK_DIR/meta-data"

echo "[3/4] Launching QEMU-KVM (8 vCPU, 12 GiB RAM, host port 8080 -> guest 8080)..."
qemu-system-x86_64 \
  -enable-kvm -machine q35,accel=kvm -cpu host -smp 8 -m 12288 \
  -drive file="$VM_DISK",if=virtio,format=qcow2 \
  -drive file="$WORK_DIR/cidata.iso",if=virtio,format=raw,readonly=on \
  -smbios type=1,serial=ds=nocloud \
  -netdev user,id=net0,hostfwd=tcp:0.0.0.0:8080-:8080,hostfwd=tcp:127.0.0.1:2222-:22 \
  -device virtio-net-pci,netdev=net0 \
  -display none -daemonize \
  -pidfile "$WORK_DIR/qemu.pid"

echo "[4/4] Waiting for SSH on 127.0.0.1:2222 to provision /opt/postagi..."
for _ in $(seq 1 60); do
  if ssh -i "$WORK_DIR/id_ed25519" -o StrictHostKeyChecking=no -o ConnectTimeout=2 -p 2222 root@127.0.0.1 "true" 2>/dev/null; then
    break
  fi
  sleep 2
done

tar -czf "$WORK_DIR/bundle.tar.gz" -C "$REPO_ROOT" VERSION os third_party
scp -i "$WORK_DIR/id_ed25519" -o StrictHostKeyChecking=no -P 2222 "$WORK_DIR/bundle.tar.gz" root@127.0.0.1:/tmp/bundle.tar.gz
ssh -i "$WORK_DIR/id_ed25519" -o StrictHostKeyChecking=no -p 2222 root@127.0.0.1 "
  set -euo pipefail
  export DEBIAN_FRONTEND=noninteractive
  apt-get update && apt-get install -y --no-install-recommends \
    bubblewrap chromium curl dbus dbus-x11 fonts-dejavu-core fonts-noto-cjk foot \
    fuse3 git grim jq libfuse2 libfuse3-dev mousepad netcat-openbsd novnc procps psmisc \
    python3 python3-aiohttp python3-fusepy python3-httpx python3-numpy python3-pil python3-pip \
    sway wayvnc wl-clipboard xwayland
  pip3 install --no-cache-dir --break-system-packages fusepy
  ln -sf /usr/bin/fusermount3 /usr/local/bin/fusermount
  mkdir -p /opt/postagi /etc/postagi/secrets
  ln -sf /usr/share/novnc /opt/postagi/novnc
  tar -xzf /tmp/bundle.tar.gz -C /opt/postagi
  chmod +x /opt/postagi/os/*.sh
  /opt/postagi/os/start_parallaxos.sh --reset-store
"
echo "ParallaxOS v0.0.1 KVM live at http://127.0.0.1:8080"
