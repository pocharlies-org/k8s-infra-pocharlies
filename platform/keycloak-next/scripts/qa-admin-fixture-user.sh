#!/bin/sh
set -eu

umask 077

# SC-7504 (dentro de DGX-1950): owns EXACTLY ONE IdP fact — the human QA
# fixture of the cluster-write guard in realm "edani": the user
# qa-admin@e-dani.com exists, is enabled, holds the password of its 1Password
# item (vault k8s-pocharlies, item keycloak-next-qa-admin, applied through the
# ExternalSecret qa-admin-fixture-user-credentials) and is a member of the
# group /edani-admins — the ONLY group the ESCRITURA_CLUSTER guard of the panel
# lets through, at the edge (the sso-chain JWT must carry it) and in the
# backend. Today qa-con-rol@e-dani.com answers 403 on the write routes
# (POST /api/cron/run, /api/connectors/restart/{name}): this fixture is the
# authenticated account that must answer 200, so the guard is testable in
# production and not only against the fake realm of the contracts.
#
# Third hook of the fixture family: the machinery (exact-username resolution,
# create, profile names, password re-application, the ensure/audit/rollback
# flows) comes from fixture-user-common.sh (OWU-28-g, SKIRM-494) and the
# group-membership half from group-fixture-user-common.sh, shared verbatim with
# skirmbooks-qa-fixture-user.sh — never forked. No realm role beyond
# default-roles-edani (which Keycloak mints with the user itself), and no group
# write other than this single membership.
#
# The group is NOT created here: /edani-admins is a fact of the realm that
# already exists — the oauth2-proxy configs (oauth2-proxy.yaml, -chat,
# -messages, -skirmshop, -hindsight) list it in allowed_groups and no manifest
# of this repo mints it. Missing here means the realm moved out from under the
# fixture: fail loud, never create an admin group from a PostSync hook.
#
# The password never appears in argv, stdout or any file this hook writes: it
# reaches kcadm through the KC_CLI_PASSWORD environment of the single
# set-password invocation (kcadm 26 reads it as the default of
# --new-password), so neither the process list nor the kcadm reply capture can
# carry it. An empty FIXTURE_PASSWORD fails before any mutation. The item
# itself is security's, created before this merged (precedent
# keycloak-next-qa, SKIRM-494).
#
# Runs INSIDE the pinned Keycloak image, which ships no awk (SC-1215). Only
# kcadm plus sed/grep/tr/wc/rm/sleep/head are invoked; the contract test
# audits this. The verdict is a sanitized JSON line.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
USERNAME="${USERNAME:-qa-admin@e-dani.com}"
USER_GROUP="${USER_GROUP:-/edani-admins}"
# The identity of this reconciler is fixed; it cannot be pointed at another
# realm, group or user through the environment. The guard compares against
# these literals, never against a variable the environment could move.
REALM_PIN="edani"
USERNAME_PIN="qa-admin@e-dani.com"
USER_GROUP_PIN="/edani-admins"
# Who owns the group this fixture joins, named in the failure if it is gone.
GROUP_OWNER="the realm itself (oauth2-proxy allowed_groups)"
# The profile names of the fixture: fixed, not secret, not switchable through
# the environment. They only have to be non-empty for the login to pass.
PROFILE_FIRST_NAME="QA"
PROFILE_LAST_NAME="Admin Fixture"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-qa-admin-fixture-admin.config
KCADM_OUT=/tmp/kcadm-qa-admin-fixture-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/fixture-user-common.sh"
. "${0%/*}/group-fixture-user-common.sh"

group_fixture_main
