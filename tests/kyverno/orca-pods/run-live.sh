#!/usr/bin/env bash
# INFRA-1894: live behaviour check of the CREATE (dry run), UPDATE (patch), DELETE and CONNECT (pods/exec) rules in
# platform/kyverno/orca-pods-admission.yaml, once the policy and the chart's admission
# ConfigMap are synced. The offline Kyverno CLI only simulates Pod CREATE.
# Run as a cluster admin with impersonation rights AFTER merge:
#   tests/kyverno/orca-pods/run-live.sh
# It creates two pods of its own in namespace orca (a workspace-labelled session pod and an
# "other" pod) and deletes only those on exit; it never touches orca-atlantic-pods-daemon-0
# or any pre-existing pod.
set -u
NS="${NS:-orca}"
K="${KUBECTL:-kubectl}"
SA1="system:serviceaccount:paseo:orca-atlantic"
SA2="system:serviceaccount:orca:orca-atlantic-pods-daemon"
POLICIES="orca-pods-workspace-create orca-pods-workspace-update orca-pods-workspace-delete orca-pods-workspace-exec"
PREFIX="orca-admision-live-$$"
SESSION="${PREFIX}-sesion"
OTHER="${PREFIX}-otro"
TMP="$(mktemp -d)"
cleanup() {
  "$K" -n "$NS" delete pod "$SESSION" "$OTHER" --ignore-not-found --wait=false >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT

bad=0
check() {
  if [ "$2" = "$3" ]; then echo "PASS  $1"; else echo "FAIL  $1 (esperaba rc=$2, salio rc=$3)"; bad=$((bad + 1)); fi
}
run_as() {
  local sa="$1"; shift
  "$K" --as="$sa" -n "$NS" "$@"
}
expect_ok() {
  local name="$1"; shift
  "$@" >/dev/null 2>"$TMP/err"
  local rc=$?
  check "$name" 0 "$rc"
  if [ "$rc" -ne 0 ]; then sed 's/^/  /' "$TMP/err" | head -3; fi
}
expect_deny() {
  local name="$1"; shift
  "$@" >/dev/null 2>"$TMP/err"
  local rc=$?
  if [ "$rc" -ne 0 ] && grep -Eqi 'denied|forbid' "$TMP/err"; then
    echo "PASS  $name"
  else
    echo "FAIL  $name (rc=$rc; no fue una denegacion de admision)"
    sed 's/^/  /' "$TMP/err" | head -3
    bad=$((bad + 1))
  fi
}

for p in $POLICIES; do
  "$K" get validatingpolicy "$p" >/dev/null 2>&1 || {
    echo "FAIL  falta la ValidatingPolicy $p sincronizada"
    exit 1
  }
done
"$K" -n "$NS" get configmap orca-atlantic-pods-admission >/dev/null 2>&1 || {
  echo "FAIL  falta el ConfigMap $NS/orca-atlantic-pods-admission (chart orca-pods)"
  exit 1
}

ENV_SH="$("$K" -n "$NS" get configmap orca-atlantic-pods-env -o json 2>/dev/null | jq -r '.data["env.sh"] // empty')"
IMAGE="${ORCA_LIVE_IMAGE:-$(printf '%s\n' "$ENV_SH" | sed -n 's/^ORCA_PODS_WORKSPACE_IMAGE=//p' | head -1)}"
IMAGE="${IMAGE%\"}"; IMAGE="${IMAGE#\"}"
[ -n "$IMAGE" ] || {
  echo "FAIL  falta ORCA_LIVE_IMAGE o la imagen en el ConfigMap $NS/orca-atlantic-pods-env"
  exit 1
}

pod() { # nombre, valor de app.kubernetes.io/name
  cat <<EOF
---
apiVersion: v1
kind: Pod
metadata:
  name: $1
  namespace: $NS
  labels:
    app.kubernetes.io/name: $2
spec:
  automountServiceAccountToken: false
  restartPolicy: Never
  securityContext:
    runAsNonRoot: true
    runAsUser: 1000
    seccompProfile: {type: RuntimeDefault}
  containers:
    - name: sleep
      image: "$IMAGE"
      command: ["/bin/bash", "-c", "sleep 3600"]
      securityContext:
        allowPrivilegeEscalation: false
        capabilities: {drop: [ALL]}
EOF
}
{ pod "$SESSION" orca-pods-workspace; pod "$OTHER" otro; } >"$TMP/pods.yaml"

"$K" -n "$NS" apply -f "$TMP/pods.yaml" >/dev/null || {
  echo "FAIL  no se pudieron crear los pods propios de la prueba"
  exit 1
}
for pod in "$SESSION" "$OTHER"; do
  "$K" -n "$NS" wait --for=condition=Ready "pod/$pod" --timeout=120s >/dev/null || {
    echo "FAIL  el pod $pod no quedo Ready"
    exit 1
  }
done

for sa in "$SA1" "$SA2"; do
  echo "--- $sa"
  expect_ok   "exec permitido sobre sesion [$sa]"   run_as "$sa" exec "$SESSION" -- /bin/true
  expect_deny "exec denegado sobre otro [$sa]"      run_as "$sa" exec "$OTHER" -- /bin/true
  expect_ok   "patch permitido sobre sesion [$sa]"  run_as "$sa" patch pod "$SESSION" --dry-run=server --type=merge -p '{"metadata":{"annotations":{"orca-pods/admision-live":"ok"}}}'
  expect_deny "patch denegado sobre otro [$sa]"     run_as "$sa" patch pod "$OTHER" --dry-run=server --type=merge -p '{"metadata":{"annotations":{"orca-pods/admision-live":"ok"}}}'
  expect_ok   "delete permitido sobre sesion [$sa]" run_as "$sa" delete pod "$SESSION" --dry-run=server
  expect_deny "delete denegado sobre otro [$sa]"    run_as "$sa" delete pod "$OTHER" --dry-run=server
done

# CREATE: los mismos casos que run-offline.sh, contra el API server y sin crear nada.
for f in "$(dirname "$0")"/allow-*.yaml "$(dirname "$0")"/deny-*.yaml; do
  name="$(basename "$f" .yaml)"
  sa="$(sed -n '1s/^# user: //p' "$f")"
  "expect_$(case "$name" in allow-*) echo ok ;; *) echo deny ;; esac)" "create $name [$sa]" run_as "$sa" create --dry-run=server -f "$f"
done

echo "failures: $bad"
exit $((bad > 0))
