#!/bin/sh
# group-fixture-user-common.sh — shared GROUP-membership machinery of the
# platform/keycloak-next fixture hooks: the ones that give a human QA fixture
# a group instead of a realm role. Two hooks use it:
#   skirmbooks-qa-fixture-user.sh (SKIRM-494): qa@e-dani.com in /skirmbooks-users
#   qa-admin-fixture-user.sh      (SC-7504): qa-admin@e-dani.com in /edani-admins
#
# Sourced, never executed, AFTER kc-admin-common.sh and fixture-user-common.sh
# (it builds on fail/nonempty_lines/kget and on the ensure/audit/rollback flows
# of the fixture machinery). Extracted by SC-7504 when the second group fixture
# cloned the first — same move SKIRM-494 made with fixture-user-common.sh: the
# org duplicados guard says extract the copy to a shared function, never fork
# it. The bodies here are the SKIRM-494 originals, byte for byte; only the
# owner of the group became the variable GROUP_OWNER.
#
# The sourcing hook defines BEFORE sourcing this file:
#   MODE, REALM, USERNAME, USER_GROUP, KCADM, ADMIN_CONFIG, KCADM_OUT and the
#   literals REALM_PIN, USERNAME_PIN, USER_GROUP_PIN — the identity this
#   reconciler refuses to be pointed at (plain assignments, never
#   ${VAR:-default}, so the environment cannot move them) — plus GROUP_OWNER,
#   the manifest or fact that owns the group, named in the failure so a missing
#   group reads as "the trunk moved" and never as a hint to create it here.
# Then it calls group_fixture_main, the only entry point: it guards the
# identity, logs in and dispatches on MODE. The guard sits inside it, LAST in
# this file: put next to assert_fixture_shape it repeats, line for line, the
# head of agentgateway-write-fixture-user.sh (the org duplicados guard).
#
# The group is NOT created here, by any of the two hooks: both join a group
# another owner holds. Runs INSIDE the pinned Keycloak image, which ships no
# awk/jq/python (SC-1215): only kcadm plus sed/grep/tr/head are invoked.

assert_fixture_shape() {
  sa_client="$(user_field serviceAccountClientId)"
  case "${sa_client}" in
    ""|null) ;;
    *) fail "${USERNAME} is the service account of ${sa_client}: the fixture must be a human user" ;;
  esac
}

# GET /groups accepts no ?path=, so the list is matched by exact path: the path
# carries no commas, and the CSV `id,path` line is kept only where the
# substitution of the suffix fitted (sed t/d, POSIX — the image's sed
# included, SC-1215).
group_id_for() {
  kget groups --fields id,path --format csv --noquotes 2>/dev/null \
    | sed -e "s#,[[:space:]]*${1}[[:space:]]*\$##" -e t -e d \
    | sed -e 's/[[:space:]]*$//' | head -1
}

assert_fixture_preconditions() {
  GID="$(group_id_for "${USER_GROUP}")"
  [ -n "${GID}" ] || \
    fail "${USER_GROUP} is missing from realm ${REALM}: owned by ${GROUP_OWNER}, refusing to create it here"
}

user_is_member() {
  kget "users/${FIXTURE_USER_ID}/groups" --fields path --format csv --noquotes 2>/dev/null \
    | nonempty_lines | grep -qxF "${USER_GROUP}"
}

fixture_grant_extra() {
  if ! user_is_member; then
    # PUT, not POST: the Keycloak REST associates groups with
    # PUT /users/{uid}/groups/{gid}; kcadm `update` on that path sends the PUT
    # with an empty body, which is what fits (same as skirmbooks-sso.sh).
    if ! "${KCADM}" update "users/${FIXTURE_USER_ID}/groups/${GID}" \
      --config "${ADMIN_CONFIG}" -r "${REALM}" > "${KCADM_OUT}" 2>&1; then
      fail "failed to put ${USERNAME} into ${USER_GROUP}: server replied [$(tr '\n' ' ' < "${KCADM_OUT}")]"
    fi
    user_is_member || \
      fail "post-ensure assertion failed: ${USERNAME} is not in ${USER_GROUP} after the membership write"
    FIXTURE_CHANGED=true
  fi
}

fixture_audit_extra() {
  assert_fixture_preconditions
  user_is_member || \
    fail "audit: ${USERNAME} is not a member of ${USER_GROUP}"
}

fixture_revoke_extra() {
  if user_is_member; then
    assert_fixture_preconditions
    if ! "${KCADM}" delete "users/${FIXTURE_USER_ID}/groups/${GID}" \
      --config "${ADMIN_CONFIG}" -r "${REALM}" > "${KCADM_OUT}" 2>&1; then
      fail "failed to remove ${USERNAME} from ${USER_GROUP}: server replied [$(tr '\n' ' ' < "${KCADM_OUT}")]"
    fi
    if user_is_member; then
      fail "${USER_GROUP} still contains ${USERNAME} after rollback"
    fi
    FIXTURE_CHANGED=true
  fi
}

fixture_report() {
  printf '{"realm":"%s","group":"%s","username":"%s","user_id":"%s","present":%s,"created":%s,"changed":%s}\n' \
    "${REALM}" "${USER_GROUP}" "${USERNAME}" "$1" "$2" "$3" "$4"
}

guard_group_fixture_identity() {
  [ "${REALM}" = "${REALM_PIN}" ] || fail "REALM is immutable for this reconciler"
  [ "${USERNAME}" = "${USERNAME_PIN}" ] || fail "USERNAME is immutable for this reconciler"
  [ "${USER_GROUP}" = "${USER_GROUP_PIN}" ] || fail "USER_GROUP is immutable for this reconciler"
  case "${MODE}" in
    ensure|audit|rollback) ;;
    *) fail "MODE must be ensure, audit, or rollback" ;;
  esac
}

group_fixture_main() {
  guard_group_fixture_identity
  login_admin
  case "${MODE}" in
    ensure)   fixture_ensure ;;
    audit)    fixture_audit ;;
    rollback) fixture_rollback ;;
  esac
}
