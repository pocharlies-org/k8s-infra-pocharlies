#!/usr/bin/env bash
# INFRA-1894: offline check of the orca-pods admission policy
# (platform/kyverno/orca-pods-admission.yaml) with the Kyverno CLI (same version as the cluster,
# v1.18.x). No cluster needed.
# Each fixture's first line `# user: <username>` is the requester the API server would see.
# Expectation: deny-* => exactly 1 policy fails; allow-* => 0 fail.
# The CLI of the cluster's Kyverno only simulates CREATE on Pods offline and needs context.yaml
# to serve resource.Get('v1','configmaps','orca','orca-atlantic-pods-admission'); the
# pods/exec (CONNECT), patch (UPDATE) and delete (DELETE) rules are pinned by
# tests/test_orca_pods_admission_policy_contract.py and tested after merge by run-live.sh.
# usage: ./run-offline.sh [path-to-kyverno-binary]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
POLICY="$(cd "$HERE/../../.." && pwd)/platform/kyverno/orca-pods-admission.yaml"
K="${1:-kyverno}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
bad=0
for f in "$HERE"/deny-*.yaml "$HERE"/allow-*.yaml; do
  name="$(basename "$f" .yaml)"
  user="$(sed -n '1s/^# user: //p' "$f")"
  printf 'apiVersion: cli.kyverno.io/v1alpha1\nkind: UserInfo\nmetadata:\n  name: u\nuserInfo:\n  username: "%s"\n' "$user" > "$TMP/user.yaml"
  out="$("$K" apply "$POLICY" --resource "$f" --userinfo "$TMP/user.yaml" --values-file "$HERE/values.yaml" --context-file "$HERE/context.yaml" --detailed-results 2>&1)"
  summary="$(printf '%s\n' "$out" | grep -E 'pass:.*fail:' | tail -1)"
  passes="$(printf '%s' "$summary" | sed -E 's/.*pass: ([0-9]+).*/\1/')"
  fails="$(printf '%s' "$summary" | sed -E 's/.*fail: ([0-9]+).*/\1/')"
  errors="$(printf '%s' "$summary" | sed -E 's/.*error: ([0-9]+).*/\1/')"
  why="$(printf '%s\n' "$out" | grep -E '^1 - ' | head -1 | cut -c1-140)"
  case "$name" in
    deny-*)  [ "$fails" = "1" ] && [ "$errors" = "0" ] && echo "PASS  $name  ($summary) [$why]" || { echo "FAIL  $name  ($summary)"; bad=$((bad+1)); };;
    allow-*) [ "$passes" = "1" ] && [ "$fails" = "0" ] && [ "$errors" = "0" ] && echo "PASS  $name  ($summary)" || { echo "FAIL  $name  ($summary) $why"; bad=$((bad+1)); };;
  esac
done
echo "failures: $bad"
exit $((bad > 0))
