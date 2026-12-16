#!/usr/bin/env bash
# Launches Notes chromelessly inside ParallaxOS My Space (V_H) without Sway comma parsing issues.
set -euo pipefail
rm -rf /home/human/.config/chromium-human 2>/dev/null || true
exec chromium \
  --no-sandbox \
  --test-type \
  --no-proxy-server \
  --disable-gpu \
  --disable-dev-shm-usage \
  --ozone-platform=wayland \
  --user-data-dir=/home/human/.config/chromium-human \
  --no-first-run \
  --no-default-browser-check \
  --disable-session-crashed-bubble \
  --disable-translate \
  --disable-features=Translate,TranslateUI \
  --lang=zh-CN \
  --app=http://127.0.0.1:8080/apps/notes
