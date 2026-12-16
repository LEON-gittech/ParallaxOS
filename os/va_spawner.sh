#!/usr/bin/env bash
# Persistent app spawner running INSIDE V_A's bwrap Sway session so Agent-opened GUI windows
# stay alive permanently after localdive finishes (enabling seamless Human Takeover!).
set -euo pipefail
Q="/run/postagi/agent/spawn.queue"
rm -f "$Q"
touch "$Q"
tail -n 0 -F "$Q" 2>/dev/null | while IFS= read -r cmd; do
  if [ -n "$cmd" ]; then
    setsid bash -lc "$cmd" >/dev/null 2>&1 </dev/null &
  fi
done
