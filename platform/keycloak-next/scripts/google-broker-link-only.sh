#!/bin/sh
set -eu

umask 077

# INFRA-1984: the Google button of the edani realm signs in existing users only.
#
# Owns, and nothing else:
#   0. "Review Profile" DISABLED in that flow, in ensure AND rollback. It shows
#      a form with an editable e-mail when the Google account lacks a required
#      field (the surname is optional at Google), and the steps below would link
#      whatever address is typed: a takeover of any user whose e-mail is known.
#      Never put it back while "Automatically set existing user" is in the flow.
#   1. The Google IdP accepts only tokens with email_verified=true, like the
#      per-web realms (platform/keycloak-sso): the link below trusts the e-mail.
#   2. In the flow "first broker login auto-link" (the Google IdP's first
#      broker login), the user-resolution sub-flow:
#        Detect Existing Broker User   REQUIRED   (added by this hook)
#        Automatically set existing user REQUIRED
#        Create User If Unique         DISABLED
#      Disabling "Create User If Unique" alone is not enough: it is also what
#      tells "Automatically set existing user" which account matched, so every
#      not-yet-linked existing user would be locked out. "Detect Existing Broker
#      User" takes that half and answers an unknown e-mail with an error page.
#      Already linked users never enter this flow.
#   3. The realm event store: sign-ups, links and Google logins kept 30 days,
#      plus admin events (without details), which is where a user created by
#      an administrator shows up.
#
# Every intermediate state of ensure and rollback creates no user that the
# target state would not (a REQUIRED execution disables the ALTERNATIVE ones).
#
# Rollback: MODE=rollback (manual/google-broker-link-only-rollback-job.yaml,
# together with the git revert, or the next PostSync re-applies the target).

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-google-broker-link-only-admin.config
IDP=google
FLOW_ALIAS="first broker login auto-link"
FLOW="first%20broker%20login%20auto-link"
SUBFLOW="${FLOW}%20User%20creation%20or%20linking"
CREATE=idp-create-user-if-unique
DETECT=idp-detect-existing-broker-user
REVIEW=idp-review-profile
LINK=idp-auto-link
RETENTION_SECONDS=2592000
EVENT_TYPES='["LOGIN","LOGIN_ERROR","REGISTER","REGISTER_ERROR","IDENTITY_PROVIDER_FIRST_LOGIN","IDENTITY_PROVIDER_FIRST_LOGIN_ERROR","IDENTITY_PROVIDER_LOGIN_ERROR","FEDERATED_IDENTITY_LINK","FEDERATED_IDENTITY_LINK_ERROR"]'

. "${0%/*}/kc-admin-common.sh"

# id,providerId,requirement,priority — one line per execution, in flow order
# (sub-flows have an empty providerId).
executions() {
  kget "authentication/flows/${FLOW}/executions" \
    --fields id,providerId,requirement,priority --format csv --noquotes | nonempty_lines
}

show_flow() {
  printf 'flow "%s" %s (level,providerId,displayName,requirement):\n' "${FLOW_ALIAS}" "$1"
  kget "authentication/flows/${FLOW}/executions" \
    --fields level,providerId,displayName,requirement --format csv --noquotes | nonempty_lines
}

# Number of executions of a provider in the flow.
count() {
  executions | sed -n "/^[^,]*,$1,/p" | line_count
}

# set_requirement <providerId> <requirement>: writes only when it differs.
set_requirement() {
  row="$(executions | sed -n "/^[^,]*,$1,/p")"
  IFS=, read -r id provider requirement priority <<EOF
${row}
EOF
  [ "${requirement}" = "$2" ] && return 0
  "${KCADM}" update "authentication/flows/${FLOW}/executions" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -b "{\"id\":\"${id}\",\"requirement\":\"$2\",\"priority\":${priority}}" >/dev/null || \
    fail "failed to set $1 to $2"
}

expect() {
  executions | sed -n "/^[^,]*,$1,$2,/p" | grep -q . || fail "$1 is not $2 after the write"
}

events() {
  "${KCADM}" update events/config --config "${ADMIN_CONFIG}" -r "${REALM}" "$@" >/dev/null || \
    fail "failed to update the event configuration"
}

case "${MODE}" in
  ensure|rollback) ;;
  *) fail "MODE must be ensure or rollback" ;;
esac

login_admin

[ "$(kget "identity-provider/instances/${IDP}" --fields firstBrokerLoginFlowAlias --format csv --noquotes)" = "${FLOW_ALIAS}" ] || \
  fail "identity provider ${IDP} does not use the flow ${FLOW_ALIAS}"
[ "$(count "${REVIEW}")" = "1" ] || fail "expected exactly one ${REVIEW} in ${FLOW_ALIAS}"
[ "$(count "${CREATE}")" = "1" ] || fail "expected exactly one ${CREATE} in ${FLOW_ALIAS}"
[ "$(count "${LINK}")" = "1" ] || fail "expected exactly one ${LINK} in ${FLOW_ALIAS}"

show_flow before

# First write of the flow, in both modes (see 0 above).
set_requirement "${REVIEW}" DISABLED
expect "${REVIEW}" DISABLED

if [ "${MODE}" = "rollback" ]; then
  if [ "$(count "${DETECT}")" != "0" ]; then
    id="$(executions | sed -n "s/^\([^,]*\),${DETECT},.*/\1/p")"
    "${KCADM}" delete "authentication/executions/${id}" --config "${ADMIN_CONFIG}" -r "${REALM}" || \
      fail "failed to delete ${DETECT}"
  fi
  set_requirement "${LINK}" ALTERNATIVE
  set_requirement "${CREATE}" ALTERNATIVE
  show_flow after
  "${KCADM}" update "identity-provider/instances/${IDP}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -s config.filteredByClaim=false >/dev/null || fail "failed to drop the email_verified filter"
  events -s eventsEnabled=false -s adminEventsEnabled=false
  printf 'rollback done: %s creates users again, email_verified filter and event store off, Review Profile stays disabled\n' "${IDP}"
  exit 0
fi

"${KCADM}" update "identity-provider/instances/${IDP}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
  -s config.filteredByClaim=true -s config.claimFilterName=email_verified -s config.claimFilterValue=true >/dev/null || \
  fail "failed to require email_verified on ${IDP}"
[ "$(kget "identity-provider/instances/${IDP}" | \
  grep -cE '"(filteredByClaim|claimFilterValue)" *: *"true"|"claimFilterName" *: *"email_verified"')" = "3" ] || \
  fail "${IDP} does not require email_verified after the write"

# The event store goes before the steps below: a failure there still leaves a trace.
events -s eventsEnabled=true -s "eventsExpiration=${RETENTION_SECONDS}" \
  -s "enabledEventTypes=${EVENT_TYPES}" \
  -s adminEventsEnabled=true -s adminEventsDetailsEnabled=false
"${KCADM}" update "realms/${REALM}" --config "${ADMIN_CONFIG}" \
  -s "attributes.adminEventsExpiration=${RETENTION_SECONDS}" >/dev/null || \
  fail "failed to set the admin event retention"

if [ "$(count "${DETECT}")" = "0" ]; then
  # Priority 5 places it before the link step (10).
  "${KCADM}" create "authentication/flows/${SUBFLOW}/executions/execution" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -b "{\"provider\":\"${DETECT}\",\"priority\":5}" >/dev/null 2>&1 || fail "failed to add ${DETECT}"
fi
set_requirement "${DETECT}" REQUIRED
set_requirement "${LINK}" REQUIRED
set_requirement "${CREATE}" DISABLED

expect "${DETECT}" REQUIRED
expect "${LINK}" REQUIRED
expect "${CREATE}" DISABLED
# The link step reads what the detect step found: order matters.
executions | sed -n "/,${DETECT},/p;/,${LINK},/p" | sed -n '1p' | grep -q ",${DETECT}," || \
  fail "${DETECT} does not run before ${LINK}"
show_flow after

printf 'event store (eventsEnabled,eventsExpiration,adminEventsEnabled): %s\n' \
  "$(kget events/config --fields eventsEnabled,eventsExpiration,adminEventsEnabled --format csv --noquotes)"
kget events/config --fields enabledEventTypes
