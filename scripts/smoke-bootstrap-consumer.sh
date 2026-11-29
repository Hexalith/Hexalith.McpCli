#!/usr/bin/env bash
# Historical bootstrap/paired consumer smoke wrapper (unwired legacy workflow; central releases invoke smoke_bootstrap_consumer.py directly).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 "$root/scripts/smoke_bootstrap_consumer.py" "$@"
