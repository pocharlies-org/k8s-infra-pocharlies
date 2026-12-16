#!/bin/sh
set -eu

umask 077

# INFRA-44 (INFRA-23 H2): reconcile the agentgateway-read:<route> realm roles,
# the individual grants to the two read principals, and the explicit client
# role-scope mappings that make the granted roles travel in minted tokens
# (SC-100 defect 6 family). Grants are individual only: any group mapping is a
# policy violation (SC-44 C6 precedent). The matrix below is the CTO ruling R2
# of 2026-09-12 and is immutable from inside this script.
#
# INFRA-45 (INFRA-23 H3) extends the matrix: the agentgateway-mcp client's
# role scope carries agentgateway-write explicitly and the client's
# fullScopeAllowed is owned as false. The flip is fail-closed in this order:
# map write into the scope, verify the measured exact 27 (the reviewed 24 plus
# the three flattened defaults, which pass the scope filter while the flag is
# still true) BEFORE touching the flag, only then set it false, and re-verify
# the exact 24 travel through the client role scope alone. If the post-flip
# token is off-matrix the flag is AUTO-RESTORED to true (read-back plus a
# confirmation mint of the exact 27) before the hook aborts: the flip is the
# live step and the service account moves ~9465 requests per 4h (measured
# baseline 2026-09-12), so an abort must not leave its token broken. MODE
# fullscope-rollback is the emergency inverse (manual Job, excluded from
# Kustomize; see RUNBOOK section 11).
#
# SC-699 (2026-09-26): the holder ALLOWLIST of the shared route role
# agentgateway-read:studio widens to a third service account,
# service-account-chat-agentgateway — its grant and client scope mapping are
# owned by chat-agentgateway-client.sh (wave 23); this hook only asserts that
# the extra holder is reviewed (see CHAT_READ_ROLE_NAMES below).
#
# INFRA-477 (2026-10-04): the holder ALLOWLIST of the shared route role
# agentgateway-read:workspace widens to service-account-jarvis-echo (the Alexa
# skill jarvis-alexa, read-only calendar access approved in
# k8s-agentgateway-pocharlies#170) — its grant and client scope mapping are
# owned by jarvis-echo-client.sh (wave 24); same rule as SC-699: this hook
# only asserts the extra holder is reviewed, and never resolves the jarvis
# client (a wave-20 hook must not depend on a wave-24 client existing).
#
# INFRA-1245 (2026-11-10, security verdict INFRA-1248): the holder ALLOWLIST
# widens to three of the five read-only identities of Nova (the voice agent,
# ns nova), each holding exactly one shared route role:
# service-account-nova-hindsight-tienda on agentgateway-read:hindsight-tienda,
# service-account-nova-hindsight-claude-personal on
# agentgateway-read:hindsight-claude-personal and service-account-nova-atlassian
# on agentgateway-read:atlassian. Their grants and client scope mappings are
# owned by hindsight-reader-client.sh (wave 24, one PostSync Job per client);
# same rule as SC-699/INFRA-477: this hook only asserts the extra holders are
# reviewed and never resolves the Nova clients. The other two Nova identities
# ride roles that are NOT in this matrix: the holder set of hindsight-personal
# belongs to the wave-25 hook (agentgateway-hindsight-personal-grants; this
# hook only grants and scopes it for the shared SA since SC-6113, see
# PERSONAL_READ_ROLE_NAME) and
# hindsight-cloudblue has no holder-set reconciler at all (INFRA-974 left it
# out of the matrix on purpose; declared in ROLES.yaml).

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
CLIENT_ID="${CLIENT_ID:-agentgateway-mcp}"
OPENCLAW_CLIENT_ID="${OPENCLAW_CLIENT_ID:-openclaw-readonly-agentgateway}"
AGENTGATEWAY_AUDIENCE="${AGENTGATEWAY_AUDIENCE:-mcp.lan.e-dani.com}"
WRITE_ROLE_NAME="${WRITE_ROLE_NAME:-agentgateway-write}"
# INFRA-1224/INFRA-1234 (2026-11-09, veredicto security INFRA-1234): el rol de ruta
# literal de /nova viaja en el plano compartido (el gate de la ruta no acepta el write
# global; k8s-agentgateway-pocharlies#272). El rol lo CREA agentgateway-domain-roles.sh
# (wave 19); este hook lo concede al SA compartido y lo mapea en el client scope, como
# hizo INFRA-45 con agentgateway-write.
NOVA_WRITE_ROLE_NAME="${NOVA_WRITE_ROLE_NAME:-agentgateway-write:nova}"
# SC-6113 (2026-11-20, decision of Dani, owner of the bank `personal`: «el personal
# quiero que se pueda consultar» — every Claude session reads claude-personal AND
# personal): the route role of /hindsight-personal rides the shared plane. The SA
# is the one the auth-proxy (127.0.0.1:8790) of the Claude CLI sessions in orca-atlantic-0
# and company-0 uses; until now /hindsight-personal answered it 403. Like
# agentgateway-write:nova, this hook grants it to the shared SA, maps it into the
# client scope (fullScopeAllowed=false: without the mapping the grant does not
# travel) and pins it in the exact minted token. The role itself is owned by the
# catalog (created by security in SC-4051) and its COMPLETE holder set by
# agentgateway-hindsight-personal-grants.sh (wave 25), where the shared SA is a
# reviewed holder; that is why it stays out of READ_ROLE_NAMES (no creation, no
# exclusivity check here, no deletion on rollback). Exact agentgateway-mcp
# token with the flag off since then: agentgateway-write + the 27 reads +
# agentgateway-write:nova + this role = 30; grants owned here = 29.
PERSONAL_READ_ROLE_NAME="${PERSONAL_READ_ROLE_NAME:-agentgateway-read:hindsight-personal}"
OPENCLAW_BASE_ROLE="${OPENCLAW_BASE_ROLE:-cto-office-send}"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-read-grants-admin.config
CLIENT_CONFIG=/tmp/kcadm-read-grants-client.config

# INFRA-380 (2026-10-13): + agentgateway-read:plaud (route /plaud, Plaud's
# official MCP — PII transcripts). Holders: exactly the two of agentgateway-
# read:gsc (agentgateway-mcp plane + openclaw-readonly). The read matrix is
# 22 roles since then: reviewed MCP token set 23 (write + 22 reads), exact 27
# with the three flattened defaults while fullScopeAllowed is true; openclaw
# carries seven read roles, eight with cto-office-send.
# INFRA-974 (2026-10-23): + agentgateway-read:hindsight-tienda (route
# /hindsight-tienda, Hindsight bank `tienda` — k8s-agentgateway-pocharlies#216,
# INFRA-942; exact 15-read contract mcp.hindsight.reads, read-only by design,
# the bank is fixed by the backend URL path). The mapping had been applied by
# hand on 2026-10-22; the live consumer is the shared MCP plane itself
# (service-account-agentgateway-mcp measured 26 requests to /hindsight-tienda
# in 4.5 h on 2026-10-23 — the role is the route gate, so removing it would
# 403 every harness agent). Security ruling INFRA-974: the tienda bank is the
# store catalogue with no provider restriction, so it may travel in the shared
# plane. agentgateway-read:hindsight-cloudblue stays OUT of this matrix on
# purpose (CloudBlue content may only go to Anthropic/local identities; its
# sole holder is the dedicated service-account-agentgateway-mac-cb, declared
# in ROLES.yaml). The read matrix is 24 roles since then: reviewed MCP token
# set 25 (write + 24 reads).
# SC-3508 (2026-10-28): + agentgateway-read:skills (route /skills, the skills
# catalogue MCP of SC-1779: skill_search and skill_load; skill_propose also
# needs agentgateway-write). Holder: service-account-agentgateway-mcp only, as
# alphalink. The read matrix is 25 roles since then: reviewed MCP token set 26
# (write + 25 reads).
# SC-4051 (2026-11-02): + agentgateway-read:hindsight-claude-personal (route
# /hindsight-claude-personal — k8s-agentgateway-pocharlies#246, SC-4050; Hindsight
# bank `claude-personal`, contract mcp.hindsight.reads, read-only by design, bank
# fixed by the backend URL path). Security ruling SC-4051: the bank is the memory
# of the Claude sessions of the machine plane, and its consumers ARE the Claude
# sessions (shared SA), so it may travel in the shared plane. The PERSONAL bank
# was kept out of the shared plane by the same verdict; SC-6113 (Dani, 20-11-2026)
# reverses that for this SA only — see PERSONAL_READ_ROLE_NAME below. It is
# still NOT in READ_ROLE_NAMES: this hook neither creates it, nor checks its
# holder set, nor deletes it on rollback (all three belong to the catalog and to
# the wave-25 hook agentgateway-hindsight-personal-grants). The read matrix is
# 27 roles since then: reviewed MCP token set 28 (write + 27 reads).
# SC-4304 (2026-11-02): + agentgateway-read:hindsight-codigo (route
# /hindsight-codigo — k8s-agentgateway-pocharlies#248; Hindsight bank `codigo`:
# the source code of the company's registry repos, one document per file,
# synced daily by the hindsight-codigo CronJob of k8s-hindsight-pocharlies with
# secret barriers at ingest (excluded paths + gitleaks: any finding leaves the
# file out); contract mcp.hindsight.reads, read-only by design, bank fixed by
# the backend URL path). Security ruling SC-4304: not a personal bank — it is
# company source code that already passed gitleaks, and its consumers are the
# sessions of the shared plane (precedent hindsight-claude-personal), so it
# rides the shared SA.
# INFRA-402 (2026-11-02): + agentgateway-read:photos (route /photos, the AI
# photo manager of epic INFRA-379 — k8s-agentgateway-pocharlies#247; five
# immutable tools, contract mcp.photos.tools in the gateway registry and
# mcp.photos.* in k8s-photos-mcp-pocharlies/CONTRACTS.yaml). Holder:
# service-account-agentgateway-mcp only, as alphalink/merchant. The delete gate
# is NOT this role: photos_delete only PROPOSES without the human role
# photos-confirm-delete (owned by
# photos-confirm-delete-grant-daniel.sh, wave 25 — never in this matrix, which
# is grants to the shared plane). The read matrix is 28 roles since then
# (26 + SC-4304's hindsight-codigo + INFRA-402's photos): reviewed MCP token
# set 29 (write + 28 reads); SC-4304 F3: + hindsight-shopify-contenido (editorial only): 29 reads, token set 30.
# SC-5492 (2026-11-15): - agentgateway-read:brain (brain-mcp retired, /brain answers 404; status removed in
# ROLES.yaml, security deletes the realm role after the merge): 28 reads, token set 29.
# SC-6964 (2026-11-29): + agentgateway-read:hindsight-arquitectura (route /hindsight-arquitectura —
# k8s-agentgateway-pocharlies#313; Hindsight bank `arquitectura`: the architecture of every project, fed by the
# hindsight-codigo Job; contract mcp.hindsight.reads, read-only). Same ruling as hindsight-codigo: company
# knowledge, not a personal bank, consumed by the shared-plane sessions, so it rides the shared SA.
READ_ROLE_NAMES="${READ_ROLE_NAMES:-agentgateway-read:alphalink,agentgateway-read:analytics,agentgateway-read:atlassian,agentgateway-read:dgx-control,agentgateway-read:gsc,agentgateway-read:hindsight-arquitectura,agentgateway-read:hindsight-claude-personal,agentgateway-read:hindsight-codigo,agentgateway-read:hindsight-shopify-contenido,agentgateway-read:hindsight-tienda,agentgateway-read:image,agentgateway-read:merchant,agentgateway-read:photos,agentgateway-read:picqer,agentgateway-read:plaud,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skills,agentgateway-read:skirmshop-plugins,agentgateway-read:social,agentgateway-read:stt,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-sre,agentgateway-read:synapse-tools,agentgateway-read:tts,agentgateway-read:weight,agentgateway-read:workspace}"
OPENCLAW_READ_ROLE_NAMES="${OPENCLAW_READ_ROLE_NAMES:-agentgateway-read:gsc,agentgateway-read:plaud,agentgateway-read:skirmshop-plugins,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-tools}"
# SC-699 (2026-09-26): chat-agentgateway holds the shared route role
# agentgateway-read:studio so its auth-proxy sidecar can pass the /studio
# route gate (INFRA-143, measured 403 by qa on 2026-09-26). This reconciler
# only widens the HOLDER ALLOWLIST of that role: the grant and the client
# scope mapping are owned by chat-agentgateway-client.sh (sync-wave 23), and
# the chat client is deliberately never resolved here — this hook runs at
# wave 20, before the chat hook may have created the client on a fresh
# bootstrap.
CHAT_READ_ROLE_NAMES="${CHAT_READ_ROLE_NAMES:-agentgateway-read:studio}"
EXPECTED_CHAT_READ_ROLE_NAMES="agentgateway-read:studio"
CHAT_SA_USERNAME="service-account-chat-agentgateway"
# INFRA-477 (2026-10-04): jarvis-echo is a reviewed holder of the shared route
# role agentgateway-read:workspace so the Alexa skill jarvis-alexa can pass
# the /workspace route gate (read-only calendar; security verdict in
# k8s-agentgateway-pocharlies#170). This reconciler only widens the HOLDER
# ALLOWLIST of that role: the grant and the client scope mapping are owned by
# jarvis-echo-client.sh (sync-wave 24), and the jarvis client is deliberately
# never resolved here (see the SC-699 precedent above).
JARVIS_READ_ROLE_NAMES="${JARVIS_READ_ROLE_NAMES:-agentgateway-read:workspace}"
EXPECTED_JARVIS_READ_ROLE_NAMES="agentgateway-read:workspace"
JARVIS_SA_USERNAME="service-account-jarvis-echo"
# SC-2005 (2026-10-07; the five Hermes secretaria holders were retired on
# 10-12-2026 in SC-7662 with the Hermes profiles): the holder ALLOWLIST widens
# to the atlassian-mcp-probe service account (SC-1834, H4 de SC-1728: the
# health probe of the Atlassian plane, holder of agentgateway-read:atlassian
# for the /atlassian-probe route; contract in k8s-agentgateway CONTRACTS.yaml,
# Deployment in k8s-observability-pocharlies). Same rule as SC-699/INFRA-477:
# this hook only asserts the extra holders are reviewed and never resolves
# their clients.
PROBE_READ_ROLE_NAMES="${PROBE_READ_ROLE_NAMES:-agentgateway-read:atlassian}"
EXPECTED_PROBE_READ_ROLE_NAMES="agentgateway-read:atlassian"
PROBE_SA_USERNAME="service-account-atlassian-mcp-probe"
# DGX-1218 (PR-2 de DGX-1209): the two identities of the Postia case agent are
# reviewed holders. correo-agente-lectura holds exactly the read roles of the
# agent's profiles (five since SC-5492 dropped brain) and no write role;
# correo-ejecutor holds agentgateway-read:shopify-admin, which /shopify-admin
# requires before its agentgateway-write:correo-ejecutor rules apply. Same rule
# as INFRA-676: grants and client scope are owned by correo-agente-client.sh
# (wave 24) and the clients are never resolved here.
CORREO_LECTURA_READ_ROLE_NAMES="${CORREO_LECTURA_READ_ROLE_NAMES:-agentgateway-read:picqer,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skirmshop-plugins,agentgateway-read:workspace}"
EXPECTED_CORREO_LECTURA_READ_ROLE_NAMES="agentgateway-read:picqer,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skirmshop-plugins,agentgateway-read:workspace"
CORREO_LECTURA_SA_USERNAME="service-account-correo-agente-lectura"
CORREO_EJECUTOR_READ_ROLE_NAMES="${CORREO_EJECUTOR_READ_ROLE_NAMES:-agentgateway-read:shopify-admin}"
EXPECTED_CORREO_EJECUTOR_READ_ROLE_NAMES="agentgateway-read:shopify-admin"
CORREO_EJECUTOR_SA_USERNAME="service-account-correo-ejecutor"
# SC-1282: the analysis platform (SC-2951/SC-2956) reads /atlassian, /social
# and /synapse. The grants were made by security in SC-2967 (admin API, outside
# this reconciler); the holder lands in the reviewed allowlist so the catalog
# and the matrix stay in parity (precedent SC-1834 probe).
ANALISIS_READ_ROLE_NAMES="${ANALISIS_READ_ROLE_NAMES:-agentgateway-read:atlassian,agentgateway-read:social,agentgateway-read:synapse}"
EXPECTED_ANALISIS_READ_ROLE_NAMES="agentgateway-read:atlassian,agentgateway-read:social,agentgateway-read:synapse"
ANALISIS_SA_USERNAME="service-account-analisis"
# SC-3805 (2026-10-31): the two human holders of the shared route role
# agentgateway-read:social — Daniel (me@e-dani.com) and Leila
# (lays84.mv@gmail.com). The grants were made by the SC-705/SC-1144 P1
# prerequisite C4 session on 2026-10-30 (admin API, outside this reconciler —
# a human grant is never re-issued by this hook, precedent SC-1282 analisis);
# the holders land in the reviewed allowlist so the catalog and the matrix
# stay in parity and the exclusivity guard accepts them on the next sync
# instead of failing the whole PostSync closed.
HUMANOS_READ_ROLE_NAMES="${HUMANOS_READ_ROLE_NAMES:-agentgateway-read:social}"
EXPECTED_HUMANOS_READ_ROLE_NAMES="agentgateway-read:social"
HUMANOS_USERNAMES="me@e-dani.com,lays84.mv@gmail.com"
# INFRA-1180 (2026-11-05, Request de la sesión tech-lead de INFRA-403): the
# human holder of the shared route role agentgateway-read:photos — Daniel
# (me@e-dani.com), the user of the native app photos-ios: its Authorization
# Code + PKCE token on the public client photos-app must carry the /photos
# route role (the delete gate adds photos-confirm-delete, owned by
# photos-confirm-delete-grant-daniel.sh). The grant is applied by
# photos-app-client.sh (sync-wave 25) — this hook never re-issues a human
# grant (SC-3805 precedent); the holder lands in the reviewed allowlist so
# the catalog and the matrix stay in parity and the exclusivity guard accepts
# him on the next sync instead of failing the whole PostSync closed.
PHOTOS_HUMAN_READ_ROLE_NAMES="${PHOTOS_HUMAN_READ_ROLE_NAMES:-agentgateway-read:photos}"
EXPECTED_PHOTOS_HUMAN_READ_ROLE_NAMES="agentgateway-read:photos"
PHOTOS_HUMAN_USERNAMES="me@e-dani.com"
# SC-6969 (2026-11-30, veredicto de security): el segundo humano revisado de
# agentgateway-read:photos — qa-sso-test, usuario de prueba de QA de la app
# nativa photos-ios (INFRA-1522, PR #624): la concesión la aplica
# photos-read-grant-qa.sh (sync-wave 25) y está declarada en ROLES.yaml y
# PRINCIPALS.md, pero este guard no la admitía y abortaba el PostSync entero
# desde el sync que la aplicó (de ahí que ensure_sa_grants no corriera y
# agentgateway-read:hindsight-arquitectura quedara sin conceder). Mismo patrón
# INFRA-1180/SC-3805: el guard solo ensancha el allowlist de titulares, nunca
# re-emite una concesión humana.
PHOTOS_QA_READ_ROLE_NAMES="${PHOTOS_QA_READ_ROLE_NAMES:-agentgateway-read:photos}"
EXPECTED_PHOTOS_QA_READ_ROLE_NAMES="agentgateway-read:photos"
PHOTOS_QA_USERNAME="qa-sso-test"
# INFRA-1189 (2026-11-05, Request de la sesión tech-lead de INFRA-218): the
# read-only fixture of the AgentGateway write-role smoke
# (scripts/smoke-write-role.sh in k8s-agentgateway-pocharlies, C7 of epic
# INFRA-218). Its OPERATOR_TOKEN must hold exactly the reads the smoke's route
# gates demand — /social and /workspace — and nothing from the write family;
# no principal of the realm had that shape (every holder of both reads also
# holds a write). Same rule as INFRA-676/DGX-1218: this reconciler only widens
# the HOLDER ALLOWLIST; the grants and the client scope are owned by
# agentgateway-smoke-operator-client.sh (sync-wave 24) and the client is never
# resolved here.
SMOKE_OPERATOR_READ_ROLE_NAMES="${SMOKE_OPERATOR_READ_ROLE_NAMES:-agentgateway-read:social,agentgateway-read:workspace}"
EXPECTED_SMOKE_OPERATOR_READ_ROLE_NAMES="agentgateway-read:social,agentgateway-read:workspace"
SMOKE_OPERATOR_SA_USERNAME="service-account-agentgateway-smoke-operator"
# INFRA-1245 (2026-11-10, security verdict INFRA-1248): the three Nova holders
# of shared route roles (grants and client scopes owned by
# hindsight-reader-client.sh, sync-wave 24). Same rule as INFRA-477: this
# reconciler only widens the HOLDER ALLOWLIST, one reviewed role per reviewed
# SA, and the Nova clients are never resolved here.
NOVA_TIENDA_READ_ROLE_NAMES="${NOVA_TIENDA_READ_ROLE_NAMES:-agentgateway-read:hindsight-tienda}"
EXPECTED_NOVA_TIENDA_READ_ROLE_NAMES="agentgateway-read:hindsight-tienda"
NOVA_TIENDA_SA_USERNAME="service-account-nova-hindsight-tienda"
NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES="${NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES:-agentgateway-read:hindsight-claude-personal}"
EXPECTED_NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES="agentgateway-read:hindsight-claude-personal"
NOVA_CLAUDE_PERSONAL_SA_USERNAME="service-account-nova-hindsight-claude-personal"
NOVA_ATLASSIAN_READ_ROLE_NAMES="${NOVA_ATLASSIAN_READ_ROLE_NAMES:-agentgateway-read:atlassian}"
EXPECTED_NOVA_ATLASSIAN_READ_ROLE_NAMES="agentgateway-read:atlassian"
NOVA_ATLASSIAN_SA_USERNAME="service-account-nova-atlassian"
# INFRA-1748 (13-12-2026, security verdict on INFRA-1748): the test instance of
# orca-pods (ns orca-pods-test) gets its own AgentGateway identity instead of
# the shared agentgateway-mcp secret, so its rotation and revocation never touch
# production. It holds exactly the shared-plane reads the umbrella gives a
# Claude session today (the whole matrix below) and nothing from the
# agentgateway-write family. Same rule as INFRA-1189: this reconciler only
# widens the HOLDER ALLOWLIST; the grants and the client scope are owned by
# orca-pods-test-agentgateway-client.sh (sync-wave 24) and the client is never
# resolved here.
ORCA_PODS_TEST_READ_ROLE_NAMES="${ORCA_PODS_TEST_READ_ROLE_NAMES:-agentgateway-read:alphalink,agentgateway-read:analytics,agentgateway-read:atlassian,agentgateway-read:dgx-control,agentgateway-read:gsc,agentgateway-read:hindsight-arquitectura,agentgateway-read:hindsight-claude-personal,agentgateway-read:hindsight-codigo,agentgateway-read:hindsight-shopify-contenido,agentgateway-read:hindsight-tienda,agentgateway-read:image,agentgateway-read:merchant,agentgateway-read:photos,agentgateway-read:picqer,agentgateway-read:plaud,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skills,agentgateway-read:skirmshop-plugins,agentgateway-read:social,agentgateway-read:stt,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-sre,agentgateway-read:synapse-tools,agentgateway-read:tts,agentgateway-read:weight,agentgateway-read:workspace}"
EXPECTED_ORCA_PODS_TEST_READ_ROLE_NAMES="agentgateway-read:alphalink,agentgateway-read:analytics,agentgateway-read:atlassian,agentgateway-read:dgx-control,agentgateway-read:gsc,agentgateway-read:hindsight-arquitectura,agentgateway-read:hindsight-claude-personal,agentgateway-read:hindsight-codigo,agentgateway-read:hindsight-shopify-contenido,agentgateway-read:hindsight-tienda,agentgateway-read:image,agentgateway-read:merchant,agentgateway-read:photos,agentgateway-read:picqer,agentgateway-read:plaud,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skills,agentgateway-read:skirmshop-plugins,agentgateway-read:social,agentgateway-read:stt,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-sre,agentgateway-read:synapse-tools,agentgateway-read:tts,agentgateway-read:weight,agentgateway-read:workspace"
ORCA_PODS_TEST_SA_USERNAME="service-account-orca-pods-test-agentgateway"
# INFRA-1776 (16-12-2026, security verdict on INFRA-1776): the production
# instance of orca-pods (ns orca) gets its own AgentGateway identity instead of
# the shared agentgateway-mcp secret, so its rotation and revocation never touch
# the rest of the platform; same grants as the test instance above. It holds
# exactly the shared-plane reads the umbrella gives a Claude session today (the
# whole matrix below) and nothing from the agentgateway-write family. Same rule
# as INFRA-1189: this reconciler only widens the HOLDER ALLOWLIST; the grants
# and the client scope are owned by orca-atlantic-pods-agentgateway-client.sh
# (sync-wave 24) and the client is never resolved here.
ORCA_ATLANTIC_PODS_READ_ROLE_NAMES="${ORCA_ATLANTIC_PODS_READ_ROLE_NAMES:-agentgateway-read:alphalink,agentgateway-read:analytics,agentgateway-read:atlassian,agentgateway-read:dgx-control,agentgateway-read:gsc,agentgateway-read:hindsight-arquitectura,agentgateway-read:hindsight-claude-personal,agentgateway-read:hindsight-codigo,agentgateway-read:hindsight-shopify-contenido,agentgateway-read:hindsight-tienda,agentgateway-read:image,agentgateway-read:merchant,agentgateway-read:photos,agentgateway-read:picqer,agentgateway-read:plaud,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skills,agentgateway-read:skirmshop-plugins,agentgateway-read:social,agentgateway-read:stt,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-sre,agentgateway-read:synapse-tools,agentgateway-read:tts,agentgateway-read:weight,agentgateway-read:workspace}"
EXPECTED_ORCA_ATLANTIC_PODS_READ_ROLE_NAMES="agentgateway-read:alphalink,agentgateway-read:analytics,agentgateway-read:atlassian,agentgateway-read:dgx-control,agentgateway-read:gsc,agentgateway-read:hindsight-arquitectura,agentgateway-read:hindsight-claude-personal,agentgateway-read:hindsight-codigo,agentgateway-read:hindsight-shopify-contenido,agentgateway-read:hindsight-tienda,agentgateway-read:image,agentgateway-read:merchant,agentgateway-read:photos,agentgateway-read:picqer,agentgateway-read:plaud,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skills,agentgateway-read:skirmshop-plugins,agentgateway-read:social,agentgateway-read:stt,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-sre,agentgateway-read:synapse-tools,agentgateway-read:tts,agentgateway-read:weight,agentgateway-read:workspace"
ORCA_ATLANTIC_PODS_SA_USERNAME="service-account-orca-atlantic-pods-agentgateway"
EXPECTED_READ_ROLE_NAMES="agentgateway-read:alphalink,agentgateway-read:analytics,agentgateway-read:atlassian,agentgateway-read:dgx-control,agentgateway-read:gsc,agentgateway-read:hindsight-arquitectura,agentgateway-read:hindsight-claude-personal,agentgateway-read:hindsight-codigo,agentgateway-read:hindsight-shopify-contenido,agentgateway-read:hindsight-tienda,agentgateway-read:image,agentgateway-read:merchant,agentgateway-read:photos,agentgateway-read:picqer,agentgateway-read:plaud,agentgateway-read:shopify,agentgateway-read:shopify-admin,agentgateway-read:skills,agentgateway-read:skirmshop-plugins,agentgateway-read:social,agentgateway-read:stt,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-sre,agentgateway-read:synapse-tools,agentgateway-read:tts,agentgateway-read:weight,agentgateway-read:workspace"
EXPECTED_OPENCLAW_READ_ROLE_NAMES="agentgateway-read:gsc,agentgateway-read:plaud,agentgateway-read:skirmshop-plugins,agentgateway-read:studio,agentgateway-read:synapse,agentgateway-read:synapse-tools"

# Measured 2026-09-12 (INFRA-44/INFRA-46): while agentgateway-mcp has
# fullScopeAllowed=true, every realm role effective for its service account
# passes the token scope filter — including default-roles-edani and the realm
# roles Keycloak flattens out of that composite (offline_access,
# uma_authorization) — so the exact expected agentgateway-mcp token set is the
# reviewed matrix PLUS these three measured defaults (26 total since
# INFRA-380; 25 at measurement time). With
# fullScopeAllowed=false the defaults do NOT travel: openclaw-readonly-
# agentgateway has the flag off, a realm scope-mapping of exactly the reviewed
# seven, and its minted token measured exactly those seven. After INFRA-45's
# flip the exact expected agentgateway-mcp set is therefore the reviewed 24.
# Both comparisons stay EXACT, never a subset: a subset check would not detect
# a role added by an attacker.
TOKEN_DEFAULT_ROLE_NAMES="default-roles-edani,offline_access,uma_authorization"

KCADM_TMP_FILES="${CLIENT_CONFIG}"
. "${0%/*}/kc-admin-common.sh"

[ "${CLIENT_ID}" = "agentgateway-mcp" ] || fail "CLIENT_ID is immutable"
[ "${OPENCLAW_CLIENT_ID}" = "openclaw-readonly-agentgateway" ] || fail "OPENCLAW_CLIENT_ID is immutable"
[ "${WRITE_ROLE_NAME}" = "agentgateway-write" ] || fail "WRITE_ROLE_NAME is immutable"
[ "${NOVA_WRITE_ROLE_NAME}" = "agentgateway-write:nova" ] || fail "NOVA_WRITE_ROLE_NAME is immutable"
[ "${PERSONAL_READ_ROLE_NAME}" = "agentgateway-read:hindsight-personal" ] || fail "PERSONAL_READ_ROLE_NAME is immutable"
[ "${OPENCLAW_BASE_ROLE}" = "cto-office-send" ] || fail "OPENCLAW_BASE_ROLE is immutable"
[ "${READ_ROLE_NAMES}" = "${EXPECTED_READ_ROLE_NAMES}" ] || \
  fail "READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${OPENCLAW_READ_ROLE_NAMES}" = "${EXPECTED_OPENCLAW_READ_ROLE_NAMES}" ] || \
  fail "OPENCLAW_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${CHAT_READ_ROLE_NAMES}" = "${EXPECTED_CHAT_READ_ROLE_NAMES}" ] || \
  fail "CHAT_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${JARVIS_READ_ROLE_NAMES}" = "${EXPECTED_JARVIS_READ_ROLE_NAMES}" ] || \
  fail "JARVIS_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${PROBE_READ_ROLE_NAMES}" = "${EXPECTED_PROBE_READ_ROLE_NAMES}" ] || \
  fail "PROBE_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${CORREO_LECTURA_READ_ROLE_NAMES}" = "${EXPECTED_CORREO_LECTURA_READ_ROLE_NAMES}" ] || \
  fail "CORREO_LECTURA_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${CORREO_EJECUTOR_READ_ROLE_NAMES}" = "${EXPECTED_CORREO_EJECUTOR_READ_ROLE_NAMES}" ] || \
  fail "CORREO_EJECUTOR_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${ANALISIS_READ_ROLE_NAMES}" = "${EXPECTED_ANALISIS_READ_ROLE_NAMES}" ] || \
  fail "ANALISIS_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${HUMANOS_READ_ROLE_NAMES}" = "${EXPECTED_HUMANOS_READ_ROLE_NAMES}" ] || \
  fail "HUMANOS_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${PHOTOS_HUMAN_READ_ROLE_NAMES}" = "${EXPECTED_PHOTOS_HUMAN_READ_ROLE_NAMES}" ] || \
  fail "PHOTOS_HUMAN_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${PHOTOS_QA_READ_ROLE_NAMES}" = "${EXPECTED_PHOTOS_QA_READ_ROLE_NAMES}" ] || \
  fail "PHOTOS_QA_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${SMOKE_OPERATOR_READ_ROLE_NAMES}" = "${EXPECTED_SMOKE_OPERATOR_READ_ROLE_NAMES}" ] || \
  fail "SMOKE_OPERATOR_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${NOVA_TIENDA_READ_ROLE_NAMES}" = "${EXPECTED_NOVA_TIENDA_READ_ROLE_NAMES}" ] || \
  fail "NOVA_TIENDA_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES}" = "${EXPECTED_NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES}" ] || \
  fail "NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${NOVA_ATLASSIAN_READ_ROLE_NAMES}" = "${EXPECTED_NOVA_ATLASSIAN_READ_ROLE_NAMES}" ] || \
  fail "NOVA_ATLASSIAN_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${ORCA_PODS_TEST_READ_ROLE_NAMES}" = "${EXPECTED_ORCA_PODS_TEST_READ_ROLE_NAMES}" ] || \
  fail "ORCA_PODS_TEST_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
[ "${ORCA_ATLANTIC_PODS_READ_ROLE_NAMES}" = "${EXPECTED_ORCA_ATLANTIC_PODS_READ_ROLE_NAMES}" ] || \
  fail "ORCA_ATLANTIC_PODS_READ_ROLE_NAMES is immutable; update the reviewed matrix and the AgentGateway enforce stories together"
case "${MODE}" in
  ensure|audit|rollback|fullscope-rollback) ;;
  *) fail "MODE must be ensure, audit, rollback, or fullscope-rollback" ;;
esac

comma_list_sorted() {
  tr ',' '\n' | sed '/^[[:space:]]*$/d' | sort | tr '\n' ',' | sed 's/,$//'
}

resolve_client() {
  client_id="$1"
  rows="$(kget clients -q "clientId=${client_id}" --fields id --format csv --noquotes | nonempty_lines)"
  [ "$(printf '%s\n' "${rows}" | line_count)" = "1" ] || fail "expected exactly one client ${client_id}"
  uuid="${rows}"
  [ "$(kget "clients/${uuid}" --fields enabled --format csv --noquotes | nonempty_lines)" = "true" ] || \
    fail "client ${client_id} is disabled"
  [ "$(kget "clients/${uuid}" --fields serviceAccountsEnabled --format csv --noquotes | nonempty_lines)" = "true" ] || \
    fail "client ${client_id} has no service account"
  sa_id="$(kget "clients/${uuid}/service-account-user" --fields id --format csv --noquotes | nonempty_lines)"
  sa_user="$(kget "clients/${uuid}/service-account-user" --fields username --format csv --noquotes | nonempty_lines)"
  [ -n "${sa_id}" ] || fail "service account id is empty for ${client_id}"
  [ "${sa_user}" = "service-account-${client_id}" ] || fail "unexpected service account username for ${client_id}"
  printf '%s %s %s' "${uuid}" "${sa_id}" "${sa_user}"
}

role_listing() {
  # Lines "name,composite" for every realm role, in one bounded call.
  kget roles -q max=500 --fields name,composite --format csv --noquotes | nonempty_lines
}

listing_has_role() {
  printf '%s\n' "$1" | grep -Fxq "${2},false"
}

listing_has_composite_role() {
  printf '%s\n' "$1" | grep -Fxq "${2},true"
}

ensure_roles_exist() {
  listing="$(role_listing)"
  created=0
  old_ifs="${IFS}"
  IFS=,
  for role in ${READ_ROLE_NAMES}; do
    IFS="${old_ifs}"
    if ! printf '%s\n' "${listing}" | grep -Fq "${role},"; then
      "${KCADM}" create roles --config "${ADMIN_CONFIG}" -r "${REALM}" \
        -s "name=${role}" \
        -s "description=Allows reads of the AgentGateway /${role#agentgateway-read:} route (INFRA-23 read authorization)" \
        -s composite=false >/dev/null 2>&1 || fail "failed to create ${role}"
      created=$((created + 1))
    fi
    IFS=,
  done
  IFS="${old_ifs}"
  CREATED_ROLES="${created}"
  verify_roles_present
}

verify_roles_present() {
  listing="$(role_listing)"
  old_ifs="${IFS}"
  IFS=,
  for role in ${READ_ROLE_NAMES}; do
    IFS="${old_ifs}"
    if listing_has_composite_role "${listing}" "${role}"; then
      fail "${role} must remain non-composite"
    fi
    listing_has_role "${listing}" "${role}" || fail "${role} is missing from the realm"
    IFS=,
  done
  IFS="${old_ifs}"
}

role_allowed_users() {
  role="$1"
  if printf '%s\n' "${OPENCLAW_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n%s\n' "${MCP_SA_USERNAME}" "${OC_SA_USERNAME}"
  else
    printf '%s\n' "${MCP_SA_USERNAME}"
  fi
  # SC-699: the chat service account is a reviewed holder of the shared route
  # role (granted by chat-agentgateway-client.sh, wave 23). Held by username
  # constant, never resolved: this hook must not depend on the chat client
  # existing at wave 20.
  if printf '%s\n' "${CHAT_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${CHAT_SA_USERNAME}"
  fi
  # INFRA-477: same rule for the jarvis-echo service account (granted by
  # jarvis-echo-client.sh, wave 24) on agentgateway-read:workspace.
  if printf '%s\n' "${JARVIS_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${JARVIS_SA_USERNAME}"
  fi
  # SC-2005/SC-7662: the atlassian-mcp-probe service account (SC-1834).
  # Held by username constant, never resolved.
  if printf '%s\n' "${PROBE_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${PROBE_SA_USERNAME}"
  fi
  # DGX-1218: same rule for the two case-agent service accounts (granted by
  # correo-agente-client.sh, wave 24).
  if printf '%s\n' "${CORREO_LECTURA_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${CORREO_LECTURA_SA_USERNAME}"
  fi
  if printf '%s\n' "${CORREO_EJECUTOR_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${CORREO_EJECUTOR_SA_USERNAME}"
  fi
  # SC-1282: same rule for the analysis platform service account (granted by
  # security in SC-2967).
  if printf '%s\n' "${ANALISIS_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${ANALISIS_SA_USERNAME}"
  fi
  # SC-3805: same rule for the two reviewed human holders of
  # agentgateway-read:social (granted by admin API in the SC-1144 C4 session;
  # this hook never re-issues a human grant).
  if printf '%s\n' "${HUMANOS_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${HUMANOS_USERNAMES}" | tr ',' '\n'
  fi
  # INFRA-1180: same rule for the reviewed human holder of
  # agentgateway-read:photos (granted by photos-app-client.sh, wave 25; this
  # hook never re-issues a human grant).
  if printf '%s\n' "${PHOTOS_HUMAN_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${PHOTOS_HUMAN_USERNAMES}" | tr ',' '\n'
  fi
  # SC-6969: same rule for the reviewed QA human holder of
  # agentgateway-read:photos (granted by photos-read-grant-qa.sh, wave 25,
  # INFRA-1522; this hook never re-issues a human grant).
  if printf '%s\n' "${PHOTOS_QA_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${PHOTOS_QA_USERNAME}"
  fi
  # INFRA-1189: same rule for the smoke fixture service account (granted by
  # agentgateway-smoke-operator-client.sh, wave 24).
  if printf '%s\n' "${SMOKE_OPERATOR_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${SMOKE_OPERATOR_SA_USERNAME}"
  fi
  # INFRA-1245: same rule for the three Nova holders of shared route roles
  # (granted by hindsight-reader-client.sh, wave 24; verdict INFRA-1248).
  if printf '%s\n' "${NOVA_TIENDA_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${NOVA_TIENDA_SA_USERNAME}"
  fi
  if printf '%s\n' "${NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${NOVA_CLAUDE_PERSONAL_SA_USERNAME}"
  fi
  if printf '%s\n' "${NOVA_ATLASSIAN_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${NOVA_ATLASSIAN_SA_USERNAME}"
  fi
  # INFRA-1748: same rule for the orca-pods test instance (granted by
  # orca-pods-test-agentgateway-client.sh, wave 24).
  if printf '%s\n' "${ORCA_PODS_TEST_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${ORCA_PODS_TEST_SA_USERNAME}"
  fi
  # INFRA-1776: same rule for the orca-pods production instance (granted by
  # orca-atlantic-pods-agentgateway-client.sh, wave 24).
  if printf '%s\n' "${ORCA_ATLANTIC_PODS_READ_ROLE_NAMES}" | tr ',' '\n' | grep -Fxq "${role}"; then
    printf '%s\n' "${ORCA_ATLANTIC_PODS_SA_USERNAME}"
  fi
}

assert_role_exclusivity() {
  role="$1"
  # Bounded role-member endpoints (same idiom as the SRE reconciler): at most
  # the allowed holders (service accounts; since SC-3805 also the two reviewed
  # humans of agentgateway-read:social), never a group. The bound is the
  # widest reviewed holder set plus one — since INFRA-1776 that is seven on
  # agentgateway-read:social (agentgateway-mcp, analisis, the smoke fixture,
  # orca-pods-test, orca-atlantic-pods and the two reviewed humans; workspace has
  # six service accounts), so max=8 is what makes an extra, unauthorized holder
  # visible.
  users="$(kget "roles/${role}/users" -q first=0 -q max=8 \
    --fields username --format csv --noquotes | nonempty_lines)"
  groups="$(kget "roles/${role}/groups" -q first=0 -q max=9 \
    --fields path --format csv --noquotes | nonempty_lines)"
  [ -z "${groups}" ] || fail "${role} is mapped to a group; group role-mapping is forbidden (SC-44 C6)"
  allowed="$(role_allowed_users "${role}")"
  if [ -n "${users}" ]; then
    while IFS= read -r username; do
      printf '%s\n' "${allowed}" | grep -Fxq "${username}" || \
        fail "${role} is mapped to an unauthorized user ${username}"
    done <<EOF
${users}
EOF
  fi
}

assert_all_roles_exclusive() {
  old_ifs="${IFS}"
  IFS=,
  for role in ${READ_ROLE_NAMES}; do
    IFS="${old_ifs}"
    assert_role_exclusivity "${role}"
    IFS=,
  done
  IFS="${old_ifs}"
}

scope_names() {
  kget "clients/$1/scope-mappings/realm" --fields name --format csv --noquotes | nonempty_lines | sort
}

grant_names() {
  kget "users/$1/role-mappings/realm" --fields name --format csv --noquotes | nonempty_lines | sort
}

grant_missing_roles() {
  # $1 = REST collection (users/<id>/role-mappings/realm or clients/<uuid>/scope-mappings/realm)
  # $2 = newline list of currently mapped names, $3 = comma list of wanted roles
  collection="$1"
  current="$2"
  wanted="$3"
  missing=""
  old_ifs="${IFS}"
  IFS=,
  for role in ${wanted}; do
    IFS="${old_ifs}"
    if ! printf '%s\n' "${current}" | grep -Fxq "${role}"; then
      role_id="$(kget "roles/${role}" --fields id --format csv --noquotes | nonempty_lines)"
      [ -n "${role_id}" ] || fail "${role} is missing from the realm"
      if [ -n "${missing}" ]; then
        missing="${missing},"
      fi
      missing="${missing}{\"id\":\"${role_id}\",\"name\":\"${role}\"}"
    fi
    IFS=,
  done
  IFS="${old_ifs}"
  if [ -n "${missing}" ]; then
    "${KCADM}" create "${collection}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
      -b "[${missing}]" >/dev/null 2>&1 || fail "failed to map roles into ${collection}"
  fi
}

assert_wanted_mapped() {
  # $1 = newline list of mapped names, $2 = comma list of wanted roles
  current="$1"
  wanted="$2"
  old_ifs="${IFS}"
  IFS=,
  for role in ${wanted}; do
    IFS="${old_ifs}"
    printf '%s\n' "${current}" | grep -Fxq "${role}" || fail "${role} is not mapped in the expected set"
    IFS=,
  done
  IFS="${old_ifs}"
}

assert_mapped_within() {
  # $1 = newline list of mapped names, $2 = newline list of allowed names
  current="$1"
  allowed="$2"
  if [ -n "${current}" ]; then
    while IFS= read -r name; do
      printf '%s\n' "${allowed}" | grep -Fxq "${name}" || \
        fail "unexpected mapped role ${name} widens the reviewed matrix"
    done <<EOF
${current}
EOF
  fi
}

resolve_clients() {
  set -- $(resolve_client "${CLIENT_ID}")
  MCP_UUID="$1" MCP_SA_ID="$2" MCP_SA_USERNAME="$3"
  set -- $(resolve_client "${OPENCLAW_CLIENT_ID}")
  OC_UUID="$1" OC_SA_ID="$2" OC_SA_USERNAME="$3"
  [ "$(kget "clients/${OC_UUID}" --fields fullScopeAllowed --format csv --noquotes | nonempty_lines)" = "false" ] || \
    fail "${OPENCLAW_CLIENT_ID} must keep fullScopeAllowed=false"
}

mcp_wanted_scope() {
  # INFRA-45: agentgateway-write is mapped explicitly so the write role keeps
  # travelling in tokens once fullScopeAllowed is off. The service account has
  # held the grant since the write-role reconciler; only the mapping was
  # missing (SC-100 defect 6 family).
  printf '%s,%s,%s,%s' "${WRITE_ROLE_NAME}" "${READ_ROLE_NAMES}" "${NOVA_WRITE_ROLE_NAME}" "${PERSONAL_READ_ROLE_NAME}"
}

mcp_wanted_scope_lines() {
  printf '%s\n%s\n%s\n%s\n' "${WRITE_ROLE_NAME}" "${READ_ROLE_NAMES}" "${NOVA_WRITE_ROLE_NAME}" "${PERSONAL_READ_ROLE_NAME}" | tr ',' '\n'
}

ensure_client_scopes() {
  grant_missing_roles "clients/${MCP_UUID}/scope-mappings/realm" "$(scope_names "${MCP_UUID}")" "$(mcp_wanted_scope)"
  grant_missing_roles "clients/${OC_UUID}/scope-mappings/realm" "$(scope_names "${OC_UUID}")" "${OPENCLAW_READ_ROLE_NAMES}"
}

verify_client_scopes() {
  mcp_scope="$(scope_names "${MCP_UUID}")"
  assert_wanted_mapped "${mcp_scope}" "$(mcp_wanted_scope)"
  assert_mapped_within "${mcp_scope}" "$(mcp_wanted_scope_lines)"

  oc_scope="$(scope_names "${OC_UUID}")"
  assert_wanted_mapped "${oc_scope}" "${OPENCLAW_READ_ROLE_NAMES}"
  assert_mapped_within "${oc_scope}" "$(printf '%s\n%s\n' "${OPENCLAW_BASE_ROLE}" "${OPENCLAW_READ_ROLE_NAMES}" | tr ',' '\n')"
}

ensure_sa_grants() {
  grant_missing_roles "users/${MCP_SA_ID}/role-mappings/realm" "$(grant_names "${MCP_SA_ID}")" "${READ_ROLE_NAMES},${NOVA_WRITE_ROLE_NAME},${PERSONAL_READ_ROLE_NAME}"
  grant_missing_roles "users/${OC_SA_ID}/role-mappings/realm" "$(grant_names "${OC_SA_ID}")" "${OPENCLAW_READ_ROLE_NAMES}"
}

verify_sa_grants() {
  mcp_grants="$(grant_names "${MCP_SA_ID}")"
  assert_wanted_mapped "${mcp_grants}" "${READ_ROLE_NAMES},${NOVA_WRITE_ROLE_NAME},${PERSONAL_READ_ROLE_NAME}"
  assert_mapped_within "${mcp_grants}" "$(printf '%s\n%s\n%s\n%s\n%s\n' default-roles-edani "${WRITE_ROLE_NAME}" "${READ_ROLE_NAMES}" "${NOVA_WRITE_ROLE_NAME}" "${PERSONAL_READ_ROLE_NAME}" | tr ',' '\n')"

  oc_grants="$(grant_names "${OC_SA_ID}")"
  assert_wanted_mapped "${oc_grants}" "${OPENCLAW_READ_ROLE_NAMES}"
  assert_mapped_within "${oc_grants}" "$(printf '%s\n%s\n%s\n' default-roles-edani "${OPENCLAW_BASE_ROLE}" "${OPENCLAW_READ_ROLE_NAMES}" | tr ',' '\n')"
}

token_realm_roles() {
  # stdin: decoded JWT claims. stdout: sorted comma list of realm_access roles.
  sed -n 's/.*"realm_access"[[:space:]]*:[[:space:]]*{[^}]*"roles"[[:space:]]*:[[:space:]]*\(\[[^]]*\]\).*/\1/p' \
    | tr -d '[]"' | tr ',' '\n' | nonempty_lines | sort | tr '\n' ',' | sed 's/,$//'
}

mint_claims() {
  # $1 = client uuid, $2 = client id. Never prints the token or the secret.
  client_secret="$(kget "clients/$1/client-secret" --fields value --format csv --noquotes | nonempty_lines)"
  [ -n "${client_secret}" ] || fail "client secret is empty for $2"
  "${KCADM}" config credentials \
    --config "${CLIENT_CONFIG}" \
    --server "${KEYCLOAK_URL}" \
    --realm "${REALM}" \
    --client "$2" \
    --secret "${client_secret}" >/dev/null 2>&1 || fail "client_credentials token mint failed for $2"
  unset client_secret
  token="$(sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "${CLIENT_CONFIG}" | head -n1)"
  [ -n "${token}" ] || fail "kcadm did not persist an access token"
  payload="$(printf '%s' "${token}" | cut -d. -f2)"
  unset token
  case $((${#payload} % 4)) in
    0) ;;
    2) payload="${payload}==" ;;
    3) payload="${payload}=" ;;
    *) fail "JWT payload has invalid base64url length" ;;
  esac
  claims="$(printf '%s' "${payload}" | tr '_-' '/+' | base64 -d 2>/dev/null)" || fail "JWT decode failed"
  unset payload
  rm -f "${CLIENT_CONFIG}"
  printf '%s' "${claims}"
}

mcp_token_expected_on() {
  # fullScopeAllowed=true: the reviewed 24 plus the three measured defaults,
  # which pass the scope filter while the flag is on (INFRA-46 measurement).
  printf '%s\n%s\n%s\n%s\n%s\n' "${WRITE_ROLE_NAME}" "${READ_ROLE_NAMES}" "${NOVA_WRITE_ROLE_NAME}" "${PERSONAL_READ_ROLE_NAME}" "${TOKEN_DEFAULT_ROLE_NAMES}" \
    | comma_list_sorted
}

mcp_token_expected_off() {
  # fullScopeAllowed=false: the defaults do not travel (measured on
  # openclaw-readonly-agentgateway: exactly its reviewed set), so the exact
  # expected set is the reviewed 24 alone.
  printf '%s\n%s\n%s\n%s\n' "${WRITE_ROLE_NAME}" "${READ_ROLE_NAMES}" "${NOVA_WRITE_ROLE_NAME}" "${PERSONAL_READ_ROLE_NAME}" | comma_list_sorted
}

check_mcp_token() {
  # $1 = expected comma list. Returns 0 when the minted agentgateway-mcp
  # token carries exactly those realm roles, non-zero otherwise. Never calls
  # fail: the post-flip caller must auto-restore fullScopeAllowed before
  # aborting (see ensure_fullscope_off).
  claims="$(mint_claims "${MCP_UUID}" "${CLIENT_ID}")" || return 1
  printf '%s' "${claims}" | grep -Eq '"azp"[[:space:]]*:[[:space:]]*"'"${CLIENT_ID}"'"' || return 1
  printf '%s' "${claims}" | grep -Fq "${AGENTGATEWAY_AUDIENCE}" || return 1
  actual="$(printf '%s' "${claims}" | token_realm_roles)"
  [ -n "${actual}" ] || return 1
  [ "${actual}" = "$1" ] || return 1
  unset claims actual
  return 0
}

verify_mcp_token() {
  # $1 = phase label used in failure messages, $2 = expected comma list. The
  # minted agentgateway-mcp token must carry exactly the expected roles.
  claims="$(mint_claims "${MCP_UUID}" "${CLIENT_ID}")" || \
    fail "minted ${CLIENT_ID} token could not be obtained (${1})"
  printf '%s' "${claims}" | grep -Eq '"azp"[[:space:]]*:[[:space:]]*"'"${CLIENT_ID}"'"' || \
    fail "minted token has wrong azp (${1})"
  printf '%s' "${claims}" | grep -Fq "${AGENTGATEWAY_AUDIENCE}" || \
    fail "minted token is missing the gateway audience (${1})"
  actual="$(printf '%s' "${claims}" | token_realm_roles)"
  [ -n "${actual}" ] || fail "minted token has no realm_access roles claim (${1})"
  [ "${actual}" = "$2" ] || \
    fail "minted ${CLIENT_ID} token realm roles are not exactly the reviewed matrix (${1})"
  unset claims actual
}

mcp_fullscope_value() {
  kget "clients/${MCP_UUID}" --fields fullScopeAllowed --format csv --noquotes | nonempty_lines
}

assert_mcp_fullscope_off() {
  [ "$(mcp_fullscope_value)" = "false" ] || \
    fail "${CLIENT_ID} must keep fullScopeAllowed=false (INFRA-45 matrix)"
}

auto_restore_fullscope_on() {
  # Emergency inverse of the flip performed by THIS run. The flag restores the
  # live token shape, so it is set first; the restoration is trusted only
  # after a read-back AND a confirmation mint of the exact 27 (the defaults
  # travel again with the flag on). If even the restore fails, abort loudly
  # for manual intervention — the flag is the last known-good token shape for
  # gateway traffic.
  "${KCADM}" update "clients/${MCP_UUID}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -s fullScopeAllowed=true >/dev/null 2>&1 || \
    fail "post-flip token is off-matrix AND fullScopeAllowed could not be restored on ${CLIENT_ID}: manual intervention required (RUNBOOK section 11)"
  [ "$(mcp_fullscope_value)" = "true" ] || \
    fail "fullScopeAllowed did not become true on ${CLIENT_ID} during auto-restore: manual intervention required (RUNBOOK section 11)"
  verify_mcp_token "auto-restored fullScopeAllowed=true" "$(mcp_token_expected_on)"
}

ensure_fullscope_off() {
  # INFRA-45 fail-closed order: (a) agentgateway-write is already mapped into
  # the client role scope by ensure_client_scopes; (b) the measured exact 27
  # (reviewed 24 plus the three defaults, which pass the scope filter while
  # the flag is still true) must travel in a minted token BEFORE the flag is
  # touched — this proves the service-account grants are intact; (c) only then
  # flip; (d) re-verify the exact 24 with the flag off, so the roles
  # demonstrably travel through the client role scope alone. If the post-flip
  # token is off-matrix, the flag is restored to true (read-back plus a
  # confirmation mint of the exact 27) before aborting: the flip is the live
  # step and the service account moves ~9465 requests per 4h (measured
  # baseline 2026-09-12), so an abort must not leave its token broken. The
  # flag itself is part of the owned matrix: an idempotent run asserts false
  # and, having flipped nothing, restores nothing — an off-matrix token in
  # steady state is drift or an attack and must fail closed without mutation.
  current="$(mcp_fullscope_value)"
  flipped=false
  case "${current}" in
    false) ;;
    true)
      verify_mcp_token "before fullScopeAllowed=false" "$(mcp_token_expected_on)"
      "${KCADM}" update "clients/${MCP_UUID}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
        -s fullScopeAllowed=false >/dev/null 2>&1 || \
        fail "failed to set fullScopeAllowed=false on ${CLIENT_ID}"
      [ "$(mcp_fullscope_value)" = "false" ] || \
        fail "fullScopeAllowed did not become false on ${CLIENT_ID}"
      flipped=true
      ;;
    *) fail "unexpected fullScopeAllowed value for ${CLIENT_ID}" ;;
  esac
  if check_mcp_token "$(mcp_token_expected_off)"; then
    return 0
  fi
  if [ "${flipped}" = "true" ]; then
    auto_restore_fullscope_on
    fail "minted ${CLIENT_ID} token after fullScopeAllowed=false is not exactly the reviewed 24; fullScopeAllowed was restored to true and confirmed with the exact 27 — aborting (RUNBOOK section 11)"
  fi
  fail "minted ${CLIENT_ID} token with fullScopeAllowed=false is not exactly the reviewed 24 (flag unchanged by this run)"
}

fullscope_rollback() {
  # Emergency inverse of ensure_fullscope_off (manual Job, RUNBOOK section 11).
  # The flag restores live traffic, so it is set first and verified after.
  # Measured 2026-09-12 (INFRA-46): with fullScopeAllowed=true the three realm
  # defaults travel again, so the fully intact expected token is the exact 27
  # (reviewed 24 plus defaults). agentgateway-write is the floor — a grants
  # rollback that already removed the read roles leaves write plus the
  # defaults, which is accepted — and nothing outside the reviewed 24 plus the
  # three measured defaults may appear.
  "${KCADM}" update "clients/${MCP_UUID}" --config "${ADMIN_CONFIG}" -r "${REALM}" \
    -s fullScopeAllowed=true >/dev/null 2>&1 || \
    fail "failed to set fullScopeAllowed=true on ${CLIENT_ID}"
  [ "$(mcp_fullscope_value)" = "true" ] || \
    fail "fullScopeAllowed did not become true on ${CLIENT_ID}"
  claims="$(mint_claims "${MCP_UUID}" "${CLIENT_ID}")" || \
    fail "minted token could not be obtained (fullscope rollback)"
  printf '%s' "${claims}" | grep -Eq '"azp"[[:space:]]*:[[:space:]]*"'"${CLIENT_ID}"'"' || \
    fail "minted token has wrong azp (fullscope rollback)"
  printf '%s' "${claims}" | grep -Fq "${AGENTGATEWAY_AUDIENCE}" || \
    fail "minted token is missing the gateway audience (fullscope rollback)"
  actual="$(printf '%s' "${claims}" | token_realm_roles)"
  [ -n "${actual}" ] || fail "minted token has no realm_access roles claim (fullscope rollback)"
  printf '%s\n' "${actual}" | tr ',' '\n' | grep -Fxq "${WRITE_ROLE_NAME}" || \
    fail "minted token is missing ${WRITE_ROLE_NAME} after fullscope rollback"
  for default_role in $(printf '%s' "${TOKEN_DEFAULT_ROLE_NAMES}" | tr ',' ' '); do
    printf '%s\n' "${actual}" | tr ',' '\n' | grep -Fxq "${default_role}" || \
      fail "minted token is missing the measured realm default ${default_role} while fullScopeAllowed=true"
  done
  assert_mapped_within "$(printf '%s\n' "${actual}" | tr ',' '\n')" \
    "$(printf '%s\n%s\n%s\n%s\n%s\n' "${WRITE_ROLE_NAME}" "${READ_ROLE_NAMES}" "${NOVA_WRITE_ROLE_NAME}" "${PERSONAL_READ_ROLE_NAME}" "${TOKEN_DEFAULT_ROLE_NAMES}" | tr ',' '\n')"
  unset claims actual
  printf '{"reconciler":"agentgateway-read-grants","mode":"fullscope-rollback","fullscope_allowed_agentgateway_mcp":true,"tokens_verified":true}\n'
}

verify_minted_tokens() {
  # Steady state after INFRA-45: the flag is false (ensure flipped it, or the
  # audit asserted it above), so the exact expected agentgateway-mcp set is
  # the reviewed 24 — the measured defaults must NOT be in it.
  verify_mcp_token "final" "$(mcp_token_expected_off)"

  claims="$(mint_claims "${OC_UUID}" "${OPENCLAW_CLIENT_ID}")"
  printf '%s' "${claims}" | grep -Eq '"azp"[[:space:]]*:[[:space:]]*"'"${OPENCLAW_CLIENT_ID}"'"' || \
    fail "minted openclaw token has wrong azp"
  printf '%s' "${claims}" | grep -Fq "${AGENTGATEWAY_AUDIENCE}" || fail "minted openclaw token is missing the gateway audience"
  if printf '%s' "${claims}" | grep -Eq '"realm_access"[[:space:]]*:[[:space:]]*\{[^}]*"roles"[[:space:]]*:[[:space:]]*\[[^]]*"'"${WRITE_ROLE_NAME}"'"'; then
    fail "minted read-only token contains ${WRITE_ROLE_NAME}"
  fi
  # Measured 2026-09-12 (INFRA-44): exactly these travel (seven roles then,
  # eight since INFRA-380); the realm
  # defaults are filtered out by fullScopeAllowed=false. If a future change
  # flips fullScopeAllowed or widens the scope-mapping, the defaults start
  # travelling and this exact comparison must fail closed until re-reviewed.
  expected="$(printf '%s\n%s\n' "${OPENCLAW_BASE_ROLE}" "${OPENCLAW_READ_ROLE_NAMES}" | comma_list_sorted)"
  actual="$(printf '%s' "${claims}" | token_realm_roles)"
  [ -n "${actual}" ] || fail "minted openclaw token has no realm_access roles claim"
  [ "${actual}" = "${expected}" ] || fail "minted ${OPENCLAW_CLIENT_ID} token realm roles are not exactly the reviewed matrix"
  unset claims actual expected
}

rollback_roles() {
  # Deleting a realm role cascades its user and client-scope mappings, so the
  # whole additive surface of this reconciler is removed in one pass. Guarded:
  # any member outside the reviewed matrix aborts before the first deletion.
  # The agentgateway-write role, its service-account grant and its client
  # scope mapping are NOT touched here: they predate this reconciler
  # (write-role job) and are needed while fullScopeAllowed=false. Neither are
  # the SA grant and scope mapping of agentgateway-read:hindsight-personal
  # (SC-6113): the role is not in READ_ROLE_NAMES and its holder set belongs to
  # the wave-25 hook, so withdrawing it is a reviewed change to both hooks
  # (plus removing the grant and scope mapping), never a side effect of this
  # rollback. To restore
  # the pre-INFRA-45 flag, run manual/agentgateway-fullscope-rollback-job.yaml
  # (RUNBOOK section 11) — the two Jobs are order-independent.
  old_ifs="${IFS}"
  IFS=,
  for role in ${READ_ROLE_NAMES}; do
    IFS="${old_ifs}"
    assert_role_exclusivity "${role}"
    IFS=,
  done
  IFS="${old_ifs}"
  old_ifs="${IFS}"
  IFS=,
  for role in ${READ_ROLE_NAMES}; do
    IFS="${old_ifs}"
    if kget "roles/${role}" --fields id >/dev/null 2>&1; then
      "${KCADM}" delete "roles/${role}" --config "${ADMIN_CONFIG}" -r "${REALM}" >/dev/null 2>&1 || \
        fail "failed to delete ${role}"
    fi
    IFS=,
  done
  IFS="${old_ifs}"
  mcp_grants="$(grant_names "${MCP_SA_ID}")"
  oc_grants="$(grant_names "${OC_SA_ID}")"
  mcp_scope="$(scope_names "${MCP_UUID}")"
  oc_scope="$(scope_names "${OC_UUID}")"
  listing="$(role_listing)"
  old_ifs="${IFS}"
  IFS=,
  for role in ${READ_ROLE_NAMES}; do
    IFS="${old_ifs}"
    if printf '%s\n' "${listing}" | grep -Fxq "${role},false"; then
      fail "${role} remains after rollback"
    fi
    if printf '%s\n%s\n%s\n%s\n' "${mcp_grants}" "${oc_grants}" "${mcp_scope}" "${oc_scope}" \
      | grep -Fxq "${role}"; then
      fail "${role} remains mapped after rollback"
    fi
    IFS=,
  done
  IFS="${old_ifs}"
  printf '{"reconciler":"agentgateway-read-grants","roles_deleted":28,"present":false}\n'
}

login_admin
resolve_clients

case "${MODE}" in
  ensure)
    ensure_roles_exist
    assert_all_roles_exclusive
    ensure_client_scopes
    verify_client_scopes
    ensure_sa_grants
    verify_sa_grants
    assert_all_roles_exclusive
    ensure_fullscope_off
    verify_minted_tokens
    printf '{"reconciler":"agentgateway-read-grants","roles":28,"created":%s,"grants_agentgateway_mcp":30,"grants_openclaw_agentgateway":6,"fullscope_allowed":false,"tokens_verified":true}\n' \
      "${CREATED_ROLES}"
    ;;
  audit)
    verify_roles_present
    assert_all_roles_exclusive
    verify_client_scopes
    verify_sa_grants
    assert_mcp_fullscope_off
    verify_minted_tokens
    printf '{"reconciler":"agentgateway-read-grants","roles":28,"created":0,"grants_agentgateway_mcp":30,"grants_openclaw_agentgateway":6,"fullscope_allowed":false,"tokens_verified":true}\n'
    ;;
  rollback)
    rollback_roles
    ;;
  fullscope-rollback)
    fullscope_rollback
    ;;
esac
