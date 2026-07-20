#!/usr/bin/env bash
# QWENFINITY convenience runner.
#   ./scripts/run.sh            -> start the control plane (real Qwen if keys present)
#   ./scripts/run.sh mock       -> start forced offline (deterministic demo)
#   ./scripts/run.sh smoke      -> run the offline end-to-end smoke test
#   ./scripts/run.sh probe      -> probe live Qwen providers
#   ./scripts/run.sh seed       -> seed Cortex with demo memories
#   ./scripts/run.sh reel [topic]-> produce one Studio reel (MP4) and print its path
#   ./scripts/run.sh test       -> run the pytest suite
set -euo pipefail
cd "$(dirname "$0")/.."
PY=./.venv/bin/python
cmd="${1:-serve}"
case "$cmd" in
  serve) exec "$PY" -m qwenfinity ;;
  mock)  QWENFINITY_FORCE_MOCK=1 exec "$PY" -m qwenfinity ;;
  smoke) QWENFINITY_FORCE_MOCK=1 exec "$PY" scripts/smoke_all.py ;;
  probe) exec "$PY" scripts/live_probe.py ;;
  seed)  exec "$PY" scripts/seed_memory.py ;;
  reel)  shift; exec "$PY" scripts/make_reel.py "$@" ;;
  test)  QWENFINITY_FORCE_MOCK=1 exec "$PY" -m pytest -q ;;
  *) echo "unknown command: $cmd"; exit 1 ;;
esac
