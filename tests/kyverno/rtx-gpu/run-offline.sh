#!/usr/bin/env bash
# SC-7014: offline check of rtx-gpu-tenants-only with the Kyverno CLI (shared runner ../run-offline.sh).
# usage: ./run-offline.sh [path-to-kyverno-binary]
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/../run-offline.sh" rtx-gpu-tenants-only "$HERE" "$@"
