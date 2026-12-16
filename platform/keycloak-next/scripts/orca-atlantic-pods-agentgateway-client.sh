#!/bin/sh
set -eu

umask 077

# The AgentGateway identity of the orca-pods PRODUCTION instance (INFRA-1776,
# security verdict of 16-12-2026): the Claude Code sessions that run in the
# workspace pods of namespace orca reach the MCP routes through the
# vendored auth-proxy sidecar with this client, never with the shared
# agentgateway-mcp secret, so rotating or revoking this instance never touches
# the rest of the platform (the same shape as the orca-pods-test client of
# INFRA-1748).
#
# The reviewed set is exactly the shared-plane reads a Claude session holds
# today: the whole agentgateway-read-grants matrix (wave 20, whose holder
# allowlist reviews this service account in ORCA_ATLANTIC_PODS_READ_ROLE_NAMES)
# plus agentgateway-read:hindsight-personal (SC-6113: every Claude session reads
# the personal bank; its holder set is owned by the wave-25 hook
# agentgateway-hindsight-personal-grants, which reviews this account). Nothing
# from the agentgateway-write family: no agentgateway-write, no
# agentgateway-write:nova, and not hindsight-cloudblue or cto-office-send.
#
# Same shape and guarantees as correo-agente-lectura (DGX-1218) and the smoke
# fixture (INFRA-1189): this hook only verifies the roles, creates/updates the
# client, maps them into the client role scope, grants them to the service
# account, converges fullScopeAllowed=false and verifies the exact minted
# token. It never creates or deletes a role.
#
# The client SECRET is not managed here: Keycloak generates it on creation and
# security copies it to the 1Password item orca-atlantic-pods-agentgateway (vault
# k8s-pocharlies), field KC_CLIENT_SECRET, which the ExternalSecret of the
# orca-pods chart (values of the production instance) reads for the sidecar
# (RUNBOOK section 25).

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
CLIENT_ID="${CLIENT_ID:-}"
AGENTGATEWAY_AUDIENCE="${AGENTGATEWAY_AUDIENCE:-mcp.lan.e-dani.com}"
MAPPER_NAME="${MAPPER_NAME:-aud-mcp}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-orca-atlantic-pods-admin.config
CLIENT_CONFIG=/tmp/kcadm-orca-atlantic-pods-client.config

# CLIENT_CONFIG holds a bearer token, so the shared trap must remove it too.
KCADM_TMP_FILES="${CLIENT_CONFIG}"
. "${0%/*}/kc-admin-common.sh"

. "$(dirname "$0")/keycloak-reconcile-lib.sh"
. "$(dirname "$0")/keycloak-scoped-client-lib.sh"

# Space-separated and sorted: its comma form is the exact token comparison.
case "${CLIENT_ID}" in
  orca-atlantic-pods-agentgateway)
    REVIEWED_ROLES="agentgateway-read:alphalink agentgateway-read:analytics agentgateway-read:atlassian agentgateway-read:dgx-control agentgateway-read:gsc agentgateway-read:hindsight-arquitectura agentgateway-read:hindsight-claude-personal agentgateway-read:hindsight-codigo agentgateway-read:hindsight-personal agentgateway-read:hindsight-shopify-contenido agentgateway-read:hindsight-tienda agentgateway-read:image agentgateway-read:merchant agentgateway-read:photos agentgateway-read:picqer agentgateway-read:plaud agentgateway-read:shopify agentgateway-read:shopify-admin agentgateway-read:skills agentgateway-read:skirmshop-plugins agentgateway-read:social agentgateway-read:stt agentgateway-read:studio agentgateway-read:synapse agentgateway-read:synapse-sre agentgateway-read:synapse-tools agentgateway-read:tts agentgateway-read:weight agentgateway-read:workspace"
    WRITE_ROLE_NAME=""
    ;;
  *) fail "unsupported immutable client" ;;
esac
validate_scoped_client_guards

login_admin
progress authenticated
run_scoped_client
