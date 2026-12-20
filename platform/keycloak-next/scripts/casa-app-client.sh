#!/bin/sh
set -eu

umask 077

# DGX-2363: cliente OIDC PUBLICO `casa-app` del realm `edani` que abre la app
# iOS casa-ios (pocharlies-org/casa-ios, bundle com.e-dani.casa) y llama con
# Bearer a https://dgx.lan.e-dani.com. Mecanismo: patron de
# photos-app-client.sh / openwebui-ios-client.sh sobre las librerias de la casa
# kc-admin-common.sh + keycloak-reconcile-lib.sh.
#
# Reconcilia (idempotente):
#   1. cliente PUBLICO `casa-app`: Authorization Code + PKCE S256, redirect
#      EXACTO y unico dgx://oauth/callback (DGXAuth.configure), webOrigins=[],
#      fullScopeAllowed=false; no es el `oauth2-proxy` compartido;
#   2. mapper `aud-casa-app` → aud = casa-app en access e introspección (mismo
#      patron que aud-dgx-app del cliente dgx-app: oauth2-proxy lo acepta por
#      oidc_extra_audiences y el dashboard por su allowlist de audiencias);
#   3. mappers `email` y `groups` (full.path) en el access token: el dashboard
#      autoriza por email y oauth2-proxy aplica allowed_groups por grupos.
#   Sin roles ni concesiones de AgentGateway. Sin secreto: client publico, no
#   hay ExternalSecret.
#   Y VERIFICA antes de dar el OK (falla si no): los booleanos del cliente, el
#   redirect exacto, webOrigins vacio, PKCE S256, los tres mappers y sus
#   claims, y el token de ejemplo (evaluate-scopes): azp=casa-app, aud con
#   casa-app, email y groups con full.path.
#
# MODE audit: solo las verificaciones. MODE rollback: desactiva el cliente
# (NUNCA lo borra: eliminar un principal es decision del CTO, PRINCIPALS.md);
# un git revert de este archivo lo restaura en el siguiente PostSync.
#
# OJO: corre DENTRO de la imagen de Keycloak, que no trae awk ni jq (SC-1215).
# Solo kcadm + sed/grep/tr/wc/rm/sleep. Nunca imprime secretos ni tokens: solo
# veredictos.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
CLIENT_ID="${CLIENT_ID:-casa-app}"
REDIRECT_URI="${REDIRECT_URI:-dgx://oauth/callback}"
MAPPER_NAME="${MAPPER_NAME:-aud-casa-app}"
AGENTGATEWAY_AUDIENCE="${AGENTGATEWAY_AUDIENCE:-casa-app}"
EMAIL_MAPPER="${EMAIL_MAPPER:-casa-app-email}"
GROUPS_MAPPER="${GROUPS_MAPPER:-casa-app-groups}"
# Usuario con el que se acuña el token de ejemplo (Dani, me@e-dani.com).
CHECK_USER_ID="${CHECK_USER_ID:-e51253a7-c137-4c6c-9fb9-af9cecd3b147}"
CHECK_USER_EMAIL="${CHECK_USER_EMAIL:-me@e-dani.com}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-casa-app-admin.config
KCADM_OUT=/tmp/kcadm-casa-app-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/keycloak-reconcile-lib.sh"

# Inmutables (contrato con casa-ios y con oauth2-proxy): renombrarlos despues
# del primer merge es un cambio de contrato.
[ "${REALM}" = "edani" ] || fail "REALM is immutable for this reconciler"
[ "${CLIENT_ID}" = "casa-app" ] || fail "CLIENT_ID is immutable"
[ "${REDIRECT_URI}" = "dgx://oauth/callback" ] || fail "REDIRECT_URI is immutable"
[ "${MAPPER_NAME}" = "aud-casa-app" ] || fail "MAPPER_NAME is immutable"
[ "${AGENTGATEWAY_AUDIENCE}" = "casa-app" ] || fail "AGENTGATEWAY_AUDIENCE is immutable"
[ "${EMAIL_MAPPER}" = "casa-app-email" ] || fail "EMAIL_MAPPER is immutable"
[ "${GROUPS_MAPPER}" = "casa-app-groups" ] || fail "GROUPS_MAPPER is immutable"
[ "${CHECK_USER_ID}" = "e51253a7-c137-4c6c-9fb9-af9cecd3b147" ] || fail "CHECK_USER_ID is immutable"
[ "${CHECK_USER_EMAIL}" = "me@e-dani.com" ] || fail "CHECK_USER_EMAIL is immutable"
case "${MODE}" in
  ensure|audit|rollback) ;;
  *) fail "MODE must be ensure, audit, or rollback" ;;
esac

upsert_client() {
  progress "${CLIENT_ID}" upsert
  uuid="$(resolve_client_exact "${CLIENT_ID}")"
  endpoint=clients
  action=create
  if [ -n "${uuid}" ]; then
    endpoint="clients/${uuid}"
    action=update
  fi
  "${KCADM}" "${action}" "${endpoint}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -s "clientId=${CLIENT_ID}" \
    -s enabled=true \
    -s publicClient=true \
    -s standardFlowEnabled=true \
    -s implicitFlowEnabled=false \
    -s directAccessGrantsEnabled=false \
    -s serviceAccountsEnabled=false \
    -s fullScopeAllowed=false \
    -s protocol=openid-connect \
    -s "redirectUris=[\"${REDIRECT_URI}\"]" \
    -s 'webOrigins=[]' \
    -s 'attributes."pkce.code.challenge.method"=S256' >/dev/null 2>&1 || \
    fail "failed to ${action} client ${CLIENT_ID}"
  CLIENT_UUID="$(require_client_exact "${CLIENT_ID}")"
  # aud=casa-app en access e introspección, nunca en el id token.
  upsert_audience_mapper
  # email y groups en el access token: dashboard por email, oauth2-proxy por
  # grupos con full.path.
  upsert_client_mapper "${EMAIL_MAPPER}" oidc-usermodel-attribute-mapper \
    -s 'config."claim.name"=email' \
    -s 'config."user.attribute"=email' \
    -s 'config."access.token.claim"=true' \
    -s 'config."id.token.claim"=false' \
    -s 'config."userinfo.token.claim"=true' \
    -s 'config."introspection.token.claim"=true'
  upsert_client_mapper "${GROUPS_MAPPER}" oidc-group-membership-mapper \
    -s 'config."claim.name"=groups' \
    -s 'config."full.path"=true' \
    -s 'config."access.token.claim"=true' \
    -s 'config."id.token.claim"=false' \
    -s 'config."userinfo.token.claim"=true' \
    -s 'config."introspection.token.claim"=true'
}

verify_client_list_fields() {
  client="$(kget "clients/${CLIENT_UUID}" --format json | tr -d '\n')"
  printf '%s' "${client}" | grep -Eq "\"redirectUris\"[[:space:]]*:[[:space:]]*\[[[:space:]]*\"${REDIRECT_URI}\"[[:space:]]*\]" || \
    { unset client; fail "client redirectUris is not exactly [\"${REDIRECT_URI}\"]"; }
  printf '%s' "${client}" | grep -Eq '"webOrigins"[[:space:]]*:[[:space:]]*\[[[:space:]]*\]' || \
    { unset client; fail "client webOrigins must be empty"; }
  printf '%s' "${client}" | grep -Eq '"pkce\.code\.challenge\.method"[[:space:]]*:[[:space:]]*"S256"' || \
    { unset client; fail "client pkce.code.challenge.method is not S256"; }
  unset client
}

verify_mapper_attr() {
  [ -n "$(mapper_uuid_optional "$1")" ] || fail "mapper $1 missing on ${CLIENT_ID}"
  mapper="$(kget "clients/${CLIENT_UUID}/protocol-mappers/models/$(mapper_uuid_optional "$1")" \
    --format json | tr -d '\n')"
  printf '%s' "${mapper}" | grep -Eq "\"$2\"[[:space:]]*:[[:space:]]*\"$3\"" || \
    { unset mapper; fail "mapper $1: $2 is not $3"; }
  unset mapper
}

verify_client_state() {
  CLIENT_UUID="$(require_client_exact "${CLIENT_ID}")"
  assert_client_boolean "${CLIENT_UUID}" enabled true
  assert_client_boolean "${CLIENT_UUID}" publicClient true
  assert_client_boolean "${CLIENT_UUID}" standardFlowEnabled true
  assert_client_boolean "${CLIENT_UUID}" implicitFlowEnabled false
  assert_client_boolean "${CLIENT_UUID}" directAccessGrantsEnabled false
  assert_client_boolean "${CLIENT_UUID}" serviceAccountsEnabled false
  assert_client_boolean "${CLIENT_UUID}" fullScopeAllowed false
  verify_client_list_fields
  verify_mapper_attr "${MAPPER_NAME}" 'included\.custom\.audience' "${AGENTGATEWAY_AUDIENCE}"
  verify_mapper_attr "${MAPPER_NAME}" 'access\.token\.claim' true
  verify_mapper_attr "${MAPPER_NAME}" 'id\.token\.claim' false
  verify_mapper_attr "${MAPPER_NAME}" 'introspection\.token\.claim' true
  verify_mapper_attr "${EMAIL_MAPPER}" 'claim\.name' email
  verify_mapper_attr "${EMAIL_MAPPER}" 'access\.token\.claim' true
  verify_mapper_attr "${GROUPS_MAPPER}" 'claim\.name' groups
  verify_mapper_attr "${GROUPS_MAPPER}" 'full\.path' true
  verify_mapper_attr "${GROUPS_MAPPER}" 'access\.token\.claim' true
}

verify_example_token() {
  # evaluate-scopes (idiom openwebui-ios-client.sh): simula la emision del
  # access token del usuario por este cliente, sin credenciales.
  access="$(kget "clients/${CLIENT_UUID}/evaluate-scopes/generate-example-access-token" \
    -q scope=openid -q "userId=${CHECK_USER_ID}" | tr -d '\n')" || fail "example access token failed"
  [ -n "${access}" ] || fail "example access token is empty"
  printf '%s' "${access}" | grep -Eq "\"azp\"[[:space:]]*:[[:space:]]*\"${CLIENT_ID}\"" || \
    { unset access; fail "example access token has wrong azp (expected ${CLIENT_ID})"; }
  printf '%s' "${access}" | grep -Eq "\"aud\"[[:space:]]*:[[:space:]]*(\"${CLIENT_ID}\"|\[[^]]*\"${CLIENT_ID}\")" || \
    { unset access; fail "example access token has no aud ${CLIENT_ID}"; }
  printf '%s' "${access}" | grep -Eq "\"email\"[[:space:]]*:[[:space:]]*\"${CHECK_USER_EMAIL}\"" || \
    { unset access; fail "example access token has no email claim for ${CHECK_USER_EMAIL}"; }
  printf '%s' "${access}" | grep -Eq '"groups"[[:space:]]*:[[:space:]]*\[[^]]*"/[^"]+"' || \
    { unset access; fail "example access token has no groups claim with full path"; }
  unset access
}

report() {
  printf '{"client_id":"%s","realm":"%s","verdict":"%s"}\n' "${CLIENT_ID}" "${REALM}" "$1"
}

login_admin

case "${MODE}" in
  ensure)
    upsert_client
    verify_client_state
    verify_example_token
    report "ensure done"
    ;;
  audit)
    verify_client_state
    verify_example_token
    report "audit done"
    ;;
  rollback)
    # Desactiva el cliente (NUNCA lo borra). Un git revert restaura todo en el
    # siguiente PostSync.
    uuid="$(resolve_client_exact "${CLIENT_ID}")"
    if [ -n "${uuid}" ]; then
      "${KCADM}" update "clients/${uuid}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
        -s enabled=false > "${KCADM_OUT}" 2>&1 || \
        fail "rollback: failed to disable ${CLIENT_ID}: server replied [$(tr '\n' ' ' < "${KCADM_OUT}")]"
      assert_client_boolean "${uuid}" enabled false
    fi
    report "rollback done"
    ;;
esac
