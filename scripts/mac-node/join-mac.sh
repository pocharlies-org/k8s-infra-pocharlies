#!/bin/bash
# INFRA-1794: join a MacBook as a k3s agent node (Colima vz VM + Tailscale inside + k3s agent).
# usage: scripts/mac-node/join-mac.sh <ssh-host> <node-name> <cpu> <mem-GiB> <disk-GiB>
# The VM size is the hard limit of what the cluster may take from the Mac; the disk is sparse
# (a cap, not a reservation). Needs: ssh to the Mac and to x86 (sudo -n, for the join token),
# the Tailscale OAuth client files read by scripts/ts_mint_authkey.py, and op-secret (registries.sh).
set -euo pipefail
H=$1 NODE=$2 CPU=$3 MEM=$4 DISK=$5
HERE="$(cd "$(dirname "$0")" && pwd)"
R="export PATH=/opt/homebrew/bin:\$PATH;"
VM="colima ssh -p k3s --"
ssh "$H" "$R command -v colima >/dev/null || brew install colima >/dev/null; mkdir -p ~/.colima/k3s-node ~/Library/Logs"
scp -q "$HERE"/k3s-mac-mounts "$HERE"/10-colima.conf "$HERE"/vm-setup.sh "$H":.colima/k3s-node/
U=$(ssh "$H" 'id -un')
ssh "$H" "$R colima start k3s --vm-type vz --cpu $CPU --memory $MEM --disk $DISK --runtime containerd --mount-type virtiofs"
ssh "$H" "$R $VM sh -c 'curl -fsSL https://tailscale.com/install.sh | sudo sh >/dev/null'"
# One-shot tagged auth key, never printed: tag:k8s nodes do not expire.
TS_AUTHKEY_REUSABLE=false TS_AUTHKEY_EXPIRY_SECONDS=600 TAILSCALE_TAGS=tag:k8s python3 "$HERE/../ts_mint_authkey.py" \
  | ssh "$H" "$R $VM sh -c 'umask 077; cat > /tmp/tskey && sudo tailscale up --auth-key=file:/tmp/tskey --hostname=$NODE-k3s; rc=\$?; rm -f /tmp/tskey; exit \$rc'"
# Agent join token copied from an existing agent, never printed.
ssh -o BatchMode=yes x86 'sudo -n sed -n "s/^K3S_TOKEN=//p" /etc/systemd/system/k3s-agent.service.env | tr -d "\"'"'"'"' \
  | ssh "$H" "$R $VM sh -c 'sudo mkdir -p /etc/rancher/k3s && sudo install -m 600 /dev/stdin /etc/rancher/k3s/token'"
ssh "$H" "$R $VM sudo sh /Users/$U/.colima/k3s-node/vm-setup.sh $NODE $U"
# Harbor pull credentials (homelab is private): same registries.yaml as the OVH nodes.
"$HERE/registries.sh" "$H"
sed "s#/Users/usuario/#/Users/$U/#" "$HERE/com.e-dani.colima-k3s.plist" | ssh "$H" "cat > ~/Library/LaunchAgents/com.e-dani.colima-k3s.plist"
# The LaunchAgent owns the VM from now on (starts it at login, restarts it if it dies).
ssh "$H" "$R colima stop k3s; launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/com.e-dani.colima-k3s.plist"
