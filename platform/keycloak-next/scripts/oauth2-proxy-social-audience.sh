#!/bin/sh
set -eu

umask 077

# DGX-2013 — audiencia `social-api` en el access token del cliente compartido
# `oauth2-proxy` (realm `edani`, el de sso-chain / dgx.e-dani.com).
#
# Para que /social funcione enmarcado en dgx.e-dani.com (chasis), el token que
# sso-chain inyecta tiene que pasar la validación de social-api (SC-1197):
# `aud` contiene `social-api` y `azp` en SOCIAL_API_ALLOWED_AZP (allí se añade
# `oauth2-proxy`; k8s-socialmedia). Decisión de Dani (DGX-2013): se ensancha el
# cliente compartido — el mapper viaja la audiencia a las ~90 rutas de sso-chain
# (inofensivo: solo social-api mira esa audiencia) y el token sigue siendo el
# del usuario (mismo reino, mismos grupos). Veredicto de security en la PR.
#
# Solo TOCA el mapper de audiencia: el cliente `oauth2-proxy` NO se crea ni se
# borra aquí (es de todo el dashboard). Idempotente; verifica como
# dgx-messages-client.sh: access token de ejemplo con aud=social-api y el ID
# token limpio (oauth2-proxy valida aud en el ID token).
#
# OJO: corre DENTRO de la imagen de Keycloak, que no trae awk (SC-1215).

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
CLIENT_ID="${CLIENT_ID:-oauth2-proxy}"
SOCIAL_AUDIENCE="${SOCIAL_AUDIENCE:-social-api}"
# Usuario con el que se acuña el token de ejemplo (Dani, me@e-dani.com).
CHECK_USER_ID="${CHECK_USER_ID:-e51253a7-c137-4c6c-9fb9-af9cecd3b147}"
AUDIENCE_MAPPER=oauth2-proxy-social-api-audience
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-oauth2-proxy-social-admin.config

. "${0%/*}/kc-admin-common.sh"

# Inmutables: oauth2-proxy fija el client_id y social-api la audiencia.
[ "${CLIENT_ID}" = "oauth2-proxy" ] || fail "CLIENT_ID is immutable"
[ "${SOCIAL_AUDIENCE}" = "social-api" ] || fail "SOCIAL_AUDIENCE is immutable"
case "${MODE}" in ensure|audit) ;; *) fail "MODE must be ensure or audit" ;; esac

progress() {
  printf '{"client_id":"%s","stage":"%s"}\n' "${CLIENT_ID}" "$1"
}

# El filtro -q del servidor es de subcadena: `oauth2-proxy` casaría con
# `oauth2-proxy-*`; resolución exacta (patrón openwebui-ios-client.sh).
resolve_client_exact() {
  rows="$(kget clients -q "clientId=$1" --fields id,clientId --format csv --noquotes | \
    nonempty_lines | while IFS= read -r line; do
      case "${line}" in
        *,*)
          if [ "${line#*,}" = "$1" ]; then
            printf '%s\n' "${line%%,*}"
          fi
          ;;
      esac
    done)"
  [ "$(printf '%s\n' "${rows}" | line_count)" -le 1 ] || fail "duplicate client $1"
  printf '%s' "${rows}"
}

require_client_exact() {
  uuid="$(resolve_client_exact "$1")"
  [ -n "${uuid}" ] || fail "client $1 is missing"
  printf '%s' "${uuid}"
}

filter_mapper_id() {
  expected="$1"
  while IFS=, read -r mapper_id mapper_name; do
    if [ "${mapper_name}" = "${expected}" ]; then
      printf '%s\n' "${mapper_id}"
    fi
  done
}

mapper_uuid_optional() {
  rows="$(kget "clients/${CLIENT_UUID}/protocol-mappers/models" \
    --fields id,name --format csv --noquotes | \
    filter_mapper_id "$1" | nonempty_lines)"
  [ "$(printf '%s\n' "${rows}" | line_count)" -le 1 ] || fail "duplicate mapper $1"
  printf '%s' "${rows}"
}

upsert_audience_mapper() {
  # Patrón dgx-messages-client.sh: la audiencia va SOLO al access token (el ID
  # token lo valida oauth2-proxy y debe seguir con aud=oauth2-proxy).
  mapper_uuid="$(mapper_uuid_optional "${AUDIENCE_MAPPER}")"
  endpoint="clients/${CLIENT_UUID}/protocol-mappers/models"
  action=create
  if [ -n "${mapper_uuid}" ]; then
    endpoint="${endpoint}/${mapper_uuid}"
    action=update
  fi
  "${KCADM}" "${action}" "${endpoint}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -s "name=${AUDIENCE_MAPPER}" \
    -s protocol=openid-connect \
    -s protocolMapper=oidc-audience-mapper \
    -s "config.\"included.custom.audience\"=${SOCIAL_AUDIENCE}" \
    -s 'config."access.token.claim"=true' \
    -s 'config."id.token.claim"=false' \
    -s 'config."introspection.token.claim"=true' >/dev/null 2>&1 || \
    fail "failed to reconcile audience mapper"
}

example_token() {
  kget "clients/${CLIENT_UUID}/evaluate-scopes/$1" \
    -q scope=openid -q "userId=${CHECK_USER_ID}" | tr -d '\n'
}

verify() {
  CLIENT_UUID="$(require_client_exact "${CLIENT_ID}")"
  [ -n "$(mapper_uuid_optional "${AUDIENCE_MAPPER}")" ] || fail "audience mapper missing"
  access="$(example_token generate-example-access-token)" || fail "example access token failed"
  [ -n "${access}" ] || fail "example access token is empty"
  printf '%s' "${access}" | grep -Eq '"azp"[[:space:]]*:[[:space:]]*"'"${CLIENT_ID}"'"' || \
    fail "example access token has wrong azp (expected ${CLIENT_ID})"
  printf '%s' "${access}" | grep -Eq '"aud"[[:space:]]*:[[:space:]]*(\[[^]]*)?"'"${SOCIAL_AUDIENCE}"'"' || \
    fail "example access token aud does not contain ${SOCIAL_AUDIENCE}"
  unset access
  idt="$(example_token generate-example-id-token)" || fail "example id token failed"
  [ -n "${idt}" ] || fail "example id token is empty"
  if printf '%s' "${idt}" | grep -Fq "\"${SOCIAL_AUDIENCE}\""; then
    fail "example id token carries ${SOCIAL_AUDIENCE}; the audience mapper must stay access-token only"
  fi
  unset idt
}

login_admin
progress authenticated
CLIENT_UUID="$(require_client_exact "${CLIENT_ID}")"
if [ "${MODE}" = ensure ]; then
  upsert_audience_mapper
  progress mapper-reconciled
fi
verify
progress verified
printf '{"client_id":"%s","aud_contains":"%s","id_token_aud_clean":true}\n' \
  "${CLIENT_ID}" "${SOCIAL_AUDIENCE}"
