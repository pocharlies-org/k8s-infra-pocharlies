#!/bin/sh
set -eu

umask 077

# INFRA-2037: the two private read roles of the secretaria desk (/hindsight-secretaria
# and /hindsight-alpha). They are outside the agentgateway-read-grants matrix on
# purpose (that matrix also grants to the shared session SA), and client
# reconcilers never create roles, so they are owned here. The grant itself belongs
# to hindsight-reader-client.sh (wave 24), the only reviewed holder.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-hindsight-secretaria-roles.config
HOLDER=service-account-orca-secretaria-agentgateway

. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/keycloak-reconcile-lib.sh"

[ "${MODE}" = "ensure" ] || fail "MODE must be ensure"
login_admin
for role in agentgateway-read:hindsight-alpha agentgateway-read:hindsight-secretaria; do
  kget "roles/${role}" --fields id >/dev/null 2>&1 || \
    "${KCADM}" create roles --config "${ADMIN_CONFIG}" -r "${REALM}" \
      -s "name=${role}" -s composite=false >/dev/null 2>&1 || fail "failed to create ${role}"
  composite="$(kget "roles/${role}" --fields composite --format csv --noquotes | nonempty_lines)"
  [ "${composite}" = "false" ] || fail "${role} must remain non-composite"
  groups="$(kget "roles/${role}/groups" -q first=0 -q max=2 --fields path --format csv --noquotes | nonempty_lines)"
  [ -z "${groups}" ] || fail "${role} is mapped to a group"
  users="$(kget "roles/${role}/users" -q first=0 -q max=3 --fields username --format csv --noquotes | nonempty_lines)"
  [ -z "${users}" ] || [ "${users}" = "${HOLDER}" ] || fail "${role} has an unauthorized user"
done
