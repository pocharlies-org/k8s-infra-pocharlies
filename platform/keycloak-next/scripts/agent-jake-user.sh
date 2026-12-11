#!/bin/sh
set -eu

umask 077

# INFRA-1741 (hallazgo de security SC-7760): owns EXACTLY ONE IdP fact — the
# identity of the agents' shared Chrome on dgx.e-dani.com in realm "edani": the
# user agent-jake@e-dani.com exists, is enabled, holds the password of its
# 1Password item (vault k8s-pocharlies, item keycloak-next-agent-jake, applied
# through the ExternalSecret agent-jake-user-credentials) and belongs to the
# group /dashboard-viewers and NOT to /company-operator. Until this principal
# existed that browser signed in as me@e-dani.com (puede_operar true, measured
# 11-12-2026): every agent driving it wrote panel commands under the operator's
# own identity. /dashboard-viewers is what oauth2-proxy admits for READING the
# panel (oauth2-proxy.yaml allowed_groups); the panel's write guards demand the
# operator/admin groups, so this identity reads and commands nothing.
#
# Fourth hook of the fixture family: the machinery (exact-username resolution,
# create, profile names, password re-application, the ensure/audit/rollback
# flows) comes from fixture-user-common.sh (OWU-28-g, SKIRM-494) and the
# group-membership half from group-fixture-user-common.sh, shared verbatim with
# skirmbooks-qa-fixture-user.sh and qa-admin-fixture-user.sh — never forked.
# What this hook adds is the optional FORBIDDEN_GROUP half of that library
# (INFRA-1741): ensure removes the user from /company-operator when it holds
# it; rollback never re-adds it. No realm role beyond default-roles-edani
# (which Keycloak mints with the user itself), and no other group write.
#
# Neither group is created here: both are facts of the realm already —
# /dashboard-viewers is listed in the oauth2-proxy allowed_groups and
# /company-operator is the panel's write group (dgx-infra
# services/dashboard/identidad_panel.py, GRUPO_OPERADOR). A missing
# /dashboard-viewers means the realm moved out from under the fixture: fail
# loud, never mint a group from a PostSync hook.
#
# The password never appears in argv, stdout or any file this hook writes: it
# reaches kcadm through the KC_CLI_PASSWORD environment of the single
# set-password invocation (kcadm 26 reads it as the default of
# --new-password), so neither the process list nor the kcadm reply capture can
# carry it. An empty FIXTURE_PASSWORD fails before any mutation. The item
# itself is security's, created before this merges (precedent
# keycloak-next-qa-admin, SC-7504).
#
# Runs INSIDE the pinned Keycloak image, which ships no awk (SC-1215). Only
# kcadm plus sed/grep/tr/wc/rm/sleep/head are invoked; the contract test
# audits this. The verdict is a sanitized JSON line.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
USERNAME="${USERNAME:-agent-jake@e-dani.com}"
USER_GROUP="${USER_GROUP:-/dashboard-viewers}"
FORBIDDEN_GROUP="${FORBIDDEN_GROUP:-/company-operator}"
# The identity of this reconciler is fixed; it cannot be pointed at another
# realm, group or user through the environment. The guard compares against
# these literals, never against a variable the environment could move.
REALM_PIN="edani"
USERNAME_PIN="agent-jake@e-dani.com"
USER_GROUP_PIN="/dashboard-viewers"
FORBIDDEN_GROUP_PIN="/company-operator"
# Who owns the group this fixture joins, named in the failure if it is gone.
GROUP_OWNER="the realm itself (oauth2-proxy allowed_groups)"
# The profile names of the fixture: fixed, not secret, not switchable through
# the environment. They only have to be non-empty for the login to pass.
PROFILE_FIRST_NAME="Agent"
PROFILE_LAST_NAME="Jake"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-agent-jake-admin.config
KCADM_OUT=/tmp/kcadm-agent-jake-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/fixture-user-common.sh"
. "${0%/*}/group-fixture-user-common.sh"

group_fixture_main
