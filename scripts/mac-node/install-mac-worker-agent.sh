#!/usr/bin/env bash
# DGX-2276: instala el agente del worker en un Mac (lo arranca launchd y lo relanza si muere).
# Uso: install-mac-worker-agent.sh <ssh-host> <mac-casa|mac-air|mac-cb> <kubeconfig-del-agente>
set -euo pipefail
HOST=$1
MAC=$2
KC=$3
DIR=$(cd "$(dirname "$0")" && pwd)
R_HOME=$(ssh "$HOST" 'echo $HOME')

ssh "$HOST" "mkdir -p '$R_HOME/.local/libexec/mac-worker-agent' '$R_HOME/.config/mac-worker-agent' '$R_HOME/Library/LaunchAgents' '$R_HOME/Library/Logs' && chmod 700 '$R_HOME/.config/mac-worker-agent'"
scp -q "$DIR/mac-worker-agent.py" "$HOST:$R_HOME/.local/libexec/mac-worker-agent/mac-worker-agent.py"
# DGX-2328 (security): el token nunca queda legible para otros: directorio 0700, copia a .new, 0600 y renombrado atómico
scp -q "$KC" "$HOST:$R_HOME/.config/mac-worker-agent/kubeconfig.new"
ssh "$HOST" "chmod 600 '$R_HOME/.config/mac-worker-agent/kubeconfig.new' && mv -f '$R_HOME/.config/mac-worker-agent/kubeconfig.new' '$R_HOME/.config/mac-worker-agent/kubeconfig'"
sed "s#__HOME__#$R_HOME#g; s#__MAC__#$MAC#g" "$DIR/com.pocharlies.mac-worker-agent.plist" |
  ssh "$HOST" "cat > '$R_HOME/Library/LaunchAgents/com.pocharlies.mac-worker-agent.plist'"
ssh "$HOST" 'uid=$(id -u); launchctl bootout gui/$uid/com.pocharlies.mac-worker-agent 2>/dev/null || true; launchctl bootstrap gui/$uid "$HOME/Library/LaunchAgents/com.pocharlies.mac-worker-agent.plist"'
echo "$MAC: agente instalado en $HOST"
