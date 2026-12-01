#!/usr/bin/env bash
# DGX-1665: offline check of spark-gpu-queue-only with the Kyverno CLI (shared runner ../run-offline.sh).
# usage: ./run-offline.sh [path-to-kyverno-binary]
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/../run-offline.sh" spark-gpu-queue-only "$HERE" "$@"
