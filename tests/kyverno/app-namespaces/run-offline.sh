#!/usr/bin/env bash
# INFRA-1982: offline check with the Kyverno CLI (v1.18.x), no cluster needed.
# usage: ./run-offline.sh [path-to-kyverno-binary]
DIR="$(cd "$(dirname "$0")" && pwd)"
rc=0
"$DIR/../run-offline.sh" externalsecret-app-namespaces-allowlist "$DIR/es" "${1:-kyverno}" || rc=1
"$DIR/../run-offline.sh" disallow-privileged-containers "$DIR/pod" "${1:-kyverno}" || rc=1
exit $rc
