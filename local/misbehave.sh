#!/usr/bin/env bash
# Make the demo app fail (on) or behave (off). Alerts fire after roughly 1-2 minutes.
set -euo pipefail
case "${1:-}" in
  on)  kubectl -n lab set env deploy/demo-app ERROR_RATE="${ERROR_RATE:-0.4}" LATENCY_MS="${LATENCY_MS:-900}" ;;
  off) kubectl -n lab set env deploy/demo-app ERROR_RATE=0 LATENCY_MS=20 ;;
  *)   echo "usage: $0 on|off   (optional env: ERROR_RATE, LATENCY_MS)" >&2; exit 2 ;;
esac
