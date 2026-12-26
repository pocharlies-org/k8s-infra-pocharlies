#!/bin/sh
set -eu

umask 077

# INFRA-2159 (security ruling on the ticket): the PUBLIC PKCE client of Dani's
# Muse app, an agent of Meta, on the /muse route of AgentGateway. The shared
# public-PKCE engine with its own identity: exactly Meta's two callbacks, its
# own audience (the public URL of the route, so the token Meta keeps opens no
# other route) and exactly one realm role, held only by Dani
# (agentgateway-muse-grant-daniel.sh).

export CLIENT_ID="agentgateway-muse-mcp"
export EXPECTED_CLIENT_ID="agentgateway-muse-mcp"
export REDIRECT_URIS="https://agent.meta.ai/api/hatch/oauth/callback https://muse.ai/api/hatch/oauth/callback"
export EXPECTED_REDIRECT_URIS="${REDIRECT_URIS}"
export AGENTGATEWAY_AUDIENCE="https://agentgateway-mcp.e-dani.com/muse"
export REALM_SCOPE_ROLE_NAMES="agentgateway-muse"
export EXPECTED_REALM_SCOPE_ROLE_NAMES="agentgateway-muse"
export ROLE_OWNER="agentgateway-muse-grant-daniel.sh"
export SCOPE_AUDIT="exact"
export ADMIN_CONFIG="${ADMIN_CONFIG:-/tmp/kcadm-agentgateway-muse-admin.config}"

exec /bin/sh "${0%/*}/agentgateway-chat-mcp-client.sh"
