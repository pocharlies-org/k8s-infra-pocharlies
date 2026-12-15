#!/bin/bash
# INFRA-1794: Harbor registries.yaml inside a Mac node's Colima VM. Same file as the OVH nodes
# (ansible/roles/k3s_worker/templates/registries.yaml.j2): both Harbor names mirror to the public
# edge, because a MacBook is not always on the house LAN, and the project homelab is private for pull.
# The robot credential is read from 1Password (op-secret, in-cluster Connect) and goes to the VM over
# stdin, never printed nor written on this host. k3s-agent reads the file only at startup: it is
# restarted only when the file changed.
# usage: scripts/mac-node/registries.sh <ssh-host>
set -euo pipefail
H=$1
HERE="$(cd "$(dirname "$0")" && pwd)"
R="export PATH=/opt/homebrew/bin:\$PATH;"
op-secret "op://k8s-pocharlies/infra-harbor-k8s-runtime-pull/dockerconfigjson" \
  | python3 -c '
import base64, json, sys
user, pw = base64.b64decode(json.load(sys.stdin)["auths"]["harbor.e-dani.com"]["auth"]).decode().split(":", 1)
tpl = open(sys.argv[1]).read()
for k, v in (("harbor_robot_username", user), ("harbor_robot_password", pw)):
    tpl = tpl.replace("{{ " + k + " }}", v.replace("\\", "\\\\").replace("\"", "\\\""))
assert "{{" not in tpl, "variable sin sustituir en la plantilla"
sys.stdout.write(tpl)' "$HERE/../../ansible/roles/k3s_worker/templates/registries.yaml.j2" \
  | ssh "$H" "$R colima ssh -p k3s -- sudo sh -c 'umask 077; f=/etc/rancher/k3s/registries.yaml; cat > \$f.new; if cmp -s \$f.new \$f; then rm \$f.new; echo sin cambios; else mv \$f.new \$f && systemctl restart k3s-agent && echo aplicado; fi'"
