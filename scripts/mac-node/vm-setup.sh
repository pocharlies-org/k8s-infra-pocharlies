#!/bin/sh
# Runs as root inside the Colima VM. $1 = node name. Token already in /etc/rancher/k3s/token.
set -e
NODE=$1; H=/Users/$2/.colima/k3s-node
IP=$(tailscale ip -4)
install -m 755 $H/k3s-mac-mounts /usr/local/bin/k3s-mac-mounts
mkdir -p /etc/systemd/system/k3s-agent.service.d
install -m 644 $H/10-colima.conf /etc/systemd/system/k3s-agent.service.d/10-colima.conf
/usr/local/bin/k3s-mac-mounts
cat > /etc/rancher/k3s/config.yaml <<CFG
server: https://100.107.21.89:6443
token-file: /etc/rancher/k3s/token
node-name: $NODE
node-ip: $IP
flannel-iface: tailscale0
data-dir: /mnt/lima-colima-k3s/rancher/k3s
node-label:
  - dedicated=mac
  - hardware=macbook
node-taint:
  - dedicated=mac:NoSchedule
CFG
curl -sfL https://get.k3s.io -o /tmp/k3s-install.sh
INSTALL_K3S_VERSION=v1.36.2+k3s1 INSTALL_K3S_EXEC=agent sh /tmp/k3s-install.sh
