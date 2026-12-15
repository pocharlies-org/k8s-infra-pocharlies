#!/usr/bin/env bash
# INFRA-1794: offline check of mac-dedicated-only with the Kyverno CLI (shared runner ../run-offline.sh).
# usage: ./run-offline.sh [path-to-kyverno-binary]
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/../run-offline.sh" mac-dedicated-only "$HERE" "$@"
