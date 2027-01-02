#!/usr/bin/env bash
# INFRA-2489: offline check of job-ttl-default (mutate) with the Kyverno CLI, same
# v1.18.x as the cluster. No cluster needed. Each fixture is named
# ttl-<N|none>-<desc>.yaml: ttl-N expects the mutated Job to end with
# spec.ttlSecondsAfterFinished == N (the owner's or the policy's), ttl-none expects
# the key absent. usage: ./run-offline.sh [path-to-kyverno-binary]
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
K="${1:-kyverno}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
python3 - "$HERE/../../../platform/kyverno/policies.yaml" "$TMP/policy.yaml" <<'PY'
import sys, yaml
docs = [d for d in yaml.safe_load_all(open(sys.argv[1])) if d]
pol = [d for d in docs if d["metadata"]["name"] == "job-ttl-default"][0]
pol["spec"].pop("webhookConfiguration", None)
yaml.safe_dump(pol, open(sys.argv[2], "w"))
PY
bad=0
for f in "$HERE"/ttl-*.yaml; do
  name="$(basename "$f" .yaml)"
  expect="${name#ttl-}"; expect="${expect%%-*}"
  out="$TMP/mutated.yaml"
  rm -f "$out"
  if ! err="$("$K" apply "$TMP/policy.yaml" --resource "$f" -o "$out" 2>&1)"; then
    echo "FAIL  $name  (kyverno apply rc!=0: $err)"
    bad=$((bad+1))
    continue
  fi
  verdict="$(python3 - "$out" "$expect" <<'PY'
import sys, yaml
jobs = [d for d in yaml.safe_load_all(open(sys.argv[1])) if d]
if len(jobs) != 1:
    print(f"expected 1 mutated Job, got {len(jobs)}")
else:
    got = jobs[0]["spec"].get("ttlSecondsAfterFinished")
    exp = None if sys.argv[2] == "none" else int(sys.argv[2])
    print("ok" if got == exp else f"expected ttl={exp}, got {got}")
PY
)"
  if [ "$verdict" = "ok" ]; then
    echo "PASS  $name  (ttl=$expect)"
  else
    echo "FAIL  $name  ($verdict)"
    bad=$((bad+1))
  fi
done
echo "failures: $bad"
exit $((bad > 0))
