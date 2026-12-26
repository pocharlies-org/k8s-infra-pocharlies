#!/bin/sh
set -eu

umask 077

# INFRA-2159: owns the realm role "agentgateway-muse" (the only way into the
# /muse route) and its direct mapping onto Daniel's user, pinned by subject.
# Creates the role if absent, non-composite, and grants it to nobody else.
# MODE rollback removes the mapping, which cuts Muse off.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
ROLE_NAME="${ROLE_NAME:-agentgateway-muse}"
USER_ID="${USER_ID:-e51253a7-c137-4c6c-9fb9-af9cecd3b147}"
USER_NAME="${USER_NAME:-me@e-dani.com}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-muse-grant-admin.config
KCADM_OUT=/tmp/kcadm-muse-grant-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/human-role-grant-daniel-lib.sh"

REALM_PIN=edani
ROLE_PIN=agentgateway-muse
USER_ID_PIN=e51253a7-c137-4c6c-9fb9-af9cecd3b147
USER_NAME_PIN=me@e-dani.com

assert_role_present() {
  if ! kget "roles/${ROLE_NAME}" --fields id >/dev/null 2>&1; then
    "${KCADM}" create roles --config "${ADMIN_CONFIG}" -r "${REALM}" \
      -s "name=${ROLE_NAME}" \
      -s "description=Dani's Muse app on the /muse route (INFRA-2159)" \
      -s composite=false >/dev/null 2>&1 || fail "failed to create ${ROLE_NAME}"
  fi
  composite="$(kget "roles/${ROLE_NAME}" --fields composite --format csv --noquotes | nonempty_lines)"
  [ "${composite}" = "false" ] || fail "${ROLE_NAME} must remain non-composite"
}

reconcile_human_grant
