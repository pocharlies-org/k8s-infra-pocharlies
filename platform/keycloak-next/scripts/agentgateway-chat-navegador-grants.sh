#!/bin/sh
set -eu

umask 077

# DGX-2616 (dictamen de security C-5/C-6): el rol de la ruta /chat-playwright,
# "agentgateway-write:chat-navegador" (realm "edani"), lo crea ESTE hook y lo
# concede de forma directa a dos humanos fijados por subject: la cuenta admin de
# Dani y la usuaria de prueba de QA del chat. A nadie mas: ampliarlo es una PR
# con dictamen nuevo. No va en agentgateway-domain-roles.sh porque aquel prohibe
# titulares humanos. Patron photos-confirm-delete-grant-daniel.sh, sobre
# human-role-grant-daniel-lib.sh. Nunca crea ni edita usuarios.
#
# MODE rollback quita solo estos dos mapeos; el rol se queda.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-chat-navegador-grants-admin.config
KCADM_OUT=/tmp/kcadm-chat-navegador-grants-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/human-role-grant-daniel-lib.sh"

REALM_PIN=edani
ROLE_NAME="agentgateway-write:chat-navegador"
ROLE_PIN="agentgateway-write:chat-navegador"
# id=usuario, separados por comas: asi los lee la guarda SC-4414.
HUMAN_GRANTEE_IDS="e51253a7-c137-4c6c-9fb9-af9cecd3b147=me@e-dani.com,1a0330c2-43d7-4a6c-b631-d3ed2a65f88a=qa-owu95@e-dani.com"

assert_role_present() {
  # Este hook es el unico dueno del rol.
  if ! kget "roles/${ROLE_NAME}" --fields id >/dev/null 2>&1; then
    "${KCADM}" create roles --config "${ADMIN_CONFIG}" -r "${REALM}" \
      -s "name=${ROLE_NAME}" \
      -s "description=Allows the AgentGateway /chat-playwright route (chat users browser, DGX-2616)" \
      -s composite=false >/dev/null 2>&1 || fail "failed to create ${ROLE_NAME}"
  fi
  composite="$(kget "roles/${ROLE_NAME}" --fields composite --format csv --noquotes | nonempty_lines)"
  [ "${composite}" = "false" ] || fail "${ROLE_NAME} must remain non-composite"
}

# Una subshell por titular: reconcile_human_grant termina con exit.
for holder in $(printf '%s' "${HUMAN_GRANTEE_IDS}" | tr ',' ' '); do
  (
    USER_ID="${holder%%=*}"
    USER_ID_PIN="${holder%%=*}"
    USER_NAME="${holder#*=}"
    USER_NAME_PIN="${holder#*=}"
    reconcile_human_grant
  )
done
