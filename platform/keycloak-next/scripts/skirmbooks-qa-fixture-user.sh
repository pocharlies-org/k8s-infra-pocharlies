#!/bin/sh
set -eu

umask 077

# SKIRM-494 (Request de la sesión en vivo de SKIRM-484): owns EXACTLY ONE IdP
# fact — the QA fixture user of the skirmbooks SSO in realm "edani": the human
# user qa@e-dani.com exists, is enabled, holds the password of its 1Password
# item (vault k8s-pocharlies, item keycloak-next-qa, applied through the
# ExternalSecret skirmbooks-qa-fixture-user-credentials) and is a member of
# the group /skirmbooks-users — the ONLY group oauth2-proxy-skirmbooks lets
# through (allowed_groups). Without this membership the proxy answers 403 and
# the web of the fiscal software cannot be validated by QA (SKIRM-484 C3).
#
# Sister of agentgateway-write-fixture-user.sh (OWU-28-g): the fixture
# machinery (exact-username resolution, create, profile names, password
# re-application, the ensure/audit/rollback flows) is shared verbatim in
# fixture-user-common.sh; the difference is the fact granted: that hook gives
# a realm role, this one gives the group membership. No realm role beyond
# default-roles-edani (which Keycloak mints with the user itself). The
# group-membership half — the identity guard, the group resolution, the PUT
# grant and its post-read — is shared in turn with qa-admin-fixture-user.sh
# (SC-7504) in group-fixture-user-common.sh, never forked.
#
# The group is NOT created here: /skirmbooks-users is owned by
# skirmbooks-sso.sh (PostSync wave 21, runs before this hook's wave 25).
# Missing here means the trunk moved out from under the fixture: fail loud,
# never create the group from this hook.
#
# The gestoria side needs no row from this hook: qa@e-dani.com is already
# nominal in gestoria_identity (skirmbooks-gestoria-src migration 0096,
# applied: status active, tenant skirmshop role owner — measured live
# 16-11-2026), so the SSO login passes requireTenantRole. If that row ever
# disappears the login answers no_principal/no_tenants: that is the gestoria
# repo's fact, not this hook's.
#
# The password never appears in argv, stdout or any file this hook writes:
# it reaches kcadm through the KC_CLI_PASSWORD environment of the single
# set-password invocation (kcadm 26 reads it as the default of
# --new-password), so neither the process list nor the kcadm reply capture
# can carry it. An empty FIXTURE_PASSWORD fails before any mutation.
#
# Runs INSIDE the pinned Keycloak image, which ships no awk (SC-1215). Only
# kcadm plus sed/grep/tr/wc/rm/sleep/head are invoked; the contract test
# audits this. The verdict is a sanitized JSON line.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
USERNAME="${USERNAME:-qa@e-dani.com}"
USER_GROUP="${USER_GROUP:-/skirmbooks-users}"
# The identity of this reconciler is fixed; it cannot be pointed at another
# realm, group or user through the environment. The guard compares against
# these literals, never against a variable the environment could move.
REALM_PIN="edani"
USERNAME_PIN="qa@e-dani.com"
USER_GROUP_PIN="/skirmbooks-users"
# Who owns the group this fixture joins, named in the failure if it is gone.
GROUP_OWNER="skirmbooks-sso.sh"
# The profile names of the fixture: fixed, not secret, not switchable through
# the environment. They only have to be non-empty for the login to pass.
PROFILE_FIRST_NAME="QA"
PROFILE_LAST_NAME="Fixture"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-skirmbooks-qa-fixture-admin.config
KCADM_OUT=/tmp/kcadm-skirmbooks-qa-fixture-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/fixture-user-common.sh"
. "${0%/*}/group-fixture-user-common.sh"

group_fixture_main
