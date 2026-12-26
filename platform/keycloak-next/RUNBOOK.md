# Keycloak SSO runbook

Keycloak is the active SSO stack. `auth-next.e-dani.com` is canonical and
`auth.e-dani.com` redirects here for old bookmarks.

## Current database location

Since 2026-08-11 Keycloak uses database `keycloak`, owned by role `keycloak`,
on `postgres-shared-rw.databases.svc.cluster.local`. Both namespaces project the
same 1Password credential from item `keycloak-next-postgres`; no password is
stored in Git. The former `keycloak/keycloak-postgres` cluster and its PVCs were
decommissioned on 2026-08-11 after the operator closed the rollback window.
Database recovery now follows the `postgres-shared` backup and restore runbook.

## 1. Seed 1Password items

The `onepassword` ClusterSecretStore resolves every `remoteRef.key` as
`<item>/<field label>` against the 1Password vault `k8s-pocharlies`, so the
item titles below are the ones the ExternalSecret manifests reference.

Required items (titles) and their fields:

```text
keycloak-next-bootstrap        admin_username, admin_password
keycloak-next-postgres         username, password
keycloak-next-oauth2-proxy     client_id, client_secret, cookie_secret
keycloak-next-dani-login-test  client_secret
keycloak-next-dani-login       password
```

`keycloak-next-dani-login-test/client_secret` must exist BEFORE the merge of
the `dani-login-test` reconciler (seeded by `security`, section 19).
`keycloak-next-dani-login/password` is seeded only with Daniel's own gesture
(ruling OWU-100); until then its ExternalSecret stays in error — expected
state, not an incident (section 19).

Using the 1Password CLI with a service account that has Read & Write on that
vault (`OP_SERVICE_ACCOUNT_TOKEN` set, never echoed):

```bash
op item create --vault k8s-pocharlies --category SECURE_NOTE \
  --title keycloak-next-bootstrap \
  admin_username=admin \
  admin_password="$(openssl rand -base64 36)"

op item create --vault k8s-pocharlies --category SECURE_NOTE \
  --title keycloak-next-postgres \
  username=keycloak \
  password="$(openssl rand -base64 36)"
```

Do not create `keycloak-next-oauth2-proxy` until Keycloak has been
bootstrapped and the confidential client exists.

Temporary Kubernetes secrets can be used if 1Password write access is
unavailable, but replace them with store-backed secrets when access is
restored.

## 2. Activate the stack

Add this resource to the root `/home/dibanez/k8s/k8s-infra-pocharlies/kustomization.yaml`:

```yaml
  - platform/keycloak-next
```

Sync with Argo. During the first sync, it is acceptable for oauth2-proxy to be
unready until the Keycloak realm/client is created and its secret is written to
1Password.

Traefik Edge must watch the `keycloak` namespace. Keep
`/home/dibanez/k8s/k8s-infra-pocharlies/networking/traefik-edge/values.yaml`
and the Helm release aligned before expecting public routes to work.

## 3. Bootstrap Keycloak

Open:

```text
https://auth-next.e-dani.com
```

Create:

- Realm: `edani`
- Groups:
  - `/edani-admins`
  - `/edani-operators`
  - `/dashboard-viewers` — solo ver el panel DGX (01-11-2026): entra por el oauth2-proxy
    compartido pero ninguna escritura lo admite (el backend pide `/edani-admins`).
- Google identity provider with callback:

```text
https://auth-next.e-dani.com/realms/edani/broker/google/endpoint
```

The live canary currently uses the 1Password item
`Grafana Google OAuth - monitor.e-dani.com` as the Google OAuth credential
source. That OAuth client originally had `https://monitor.e-dani.com/login/google`
as its redirect URI, so Google Cloud must also authorize the Keycloak callback
above before Gmail login can complete.

Create a confidential OIDC client for oauth2-proxy:

- Client ID: `oauth2-proxy`
- Valid redirect URI:

```text
https://auth-next.e-dani.com/oauth2/callback
```

- Valid post logout redirect URI:

```text
https://auth-next.e-dani.com/*
```

Add a groups mapper so oauth2-proxy receives a `groups` claim.

## 4. Seed oauth2-proxy secret

After creating the Keycloak client:

```bash
op item create --vault k8s-pocharlies --category SECURE_NOTE \
  --title keycloak-next-oauth2-proxy \
  client_id=oauth2-proxy \
  client_secret="<client secret from Keycloak>" \
  cookie_secret="$(openssl rand 32 | base64 | tr "+/" "-_" | tr -d "=")"  # base64url: oauth2-proxy v7.15.2 no acepta base64 estándar
```

Force-sync the ExternalSecret if needed:

```bash
kubectl annotate externalsecret -n keycloak oauth2-proxy-secrets \
  force-sync="$(date +%s)" --overwrite
```

## 5. Verify a protected route

Open a route that uses the `keycloak/sso-chain` middleware, for example
`https://dgx.e-dani.com/` or a non-bypassed public admin route.

Expected flow:

1. Redirect to Keycloak at `auth-next.e-dani.com/realms/edani/...`.
2. Login with Google, or with the local break-glass user before Google is wired.
3. User is accepted only if it belongs to `/edani-admins` or `/edani-operators`.
4. The original service receives oauth2-proxy auth headers such as
   `X-Auth-Request-Email`.

## 6. Protect services

For Traefik routes, attach:

```yaml
middlewares:
  - name: sso-chain
    namespace: keycloak
```

For external Nginx `auth_request` checks, use:

```text
https://auth-next.e-dani.com/oauth2/auth
```

## 7. Coordinated AgentGateway write-role cutover

The live `agentgateway-mcp` client is confidential, has service accounts enabled,
and currently has only Keycloak default roles. OpenClaw uses that one service
identity for every browser session, so the role must not be granted until the
privileged OpenClaw plane is restricted to admins.

Required changes:

- OpenClaw privileged-plane PR: <https://github.com/pocharlies-org/k8s-openclaw-qwen36-pocharlies/pull/24>
- AgentGateway CEL policy PR: <https://github.com/pocharlies-org/k8s-agentgateway-pocharlies/pull/2>
- this Keycloak bootstrap PR

Do not merge or sync any of the three independently. During the approved window:

1. pause new OpenClaw work and confirm the Telegram/social plane is unaffected;
2. sync the admin-only OpenClaw plane (PR 24); its MCP proxy fails closed until
   the service token has the role;
3. sync this infra revision. The PostSync hook creates/maps the role and emits
   only a sanitized JSON assertion such as:

   ```json
   {"client_id":"agentgateway-mcp","realm_role":"agentgateway-write","present":true,"exclusive_service_account":true}
   ```

4. inspect the hook result without printing a JWT or credential:

   ```bash
   kubectl -n keycloak logs job/keycloak-agentgateway-write-role -c reconcile-role
   ```

5. sync the AgentGateway CEL policy (PR 2);
6. run its list-only two-token smoke. The operator token must retain reads and
   see no write tools; the admin token must see representative write tools;
7. run the OpenClaw Workboard and strict Codex smokes.

The hook is idempotent. It refuses to proceed if `agentgateway-write` is
composite, mapped to a group, mapped to any user other than the exact service
account and the single pinned human grantee of OWU-80 (section 16), or missing
from a freshly minted service token.

### State rollback

Reverting Git alone does not remove a Keycloak database role. Roll back explicitly:

1. first set `GATEWAY_WRITE=false` and `SOCIAL_WRITE_RULE=false` in the
   AgentGateway production overlay and verify mutating tools are absent;
2. keep operators denied from the privileged OpenClaw plane;
3. apply the manual rollback Job (it is deliberately excluded from Kustomize):

   ```bash
   kubectl apply -f platform/keycloak-next/manual/agentgateway-write-role-rollback-job.yaml
   kubectl -n keycloak wait --for=condition=complete \
     job/keycloak-agentgateway-write-role-rollback --timeout=300s
   kubectl -n keycloak logs job/keycloak-agentgateway-write-role-rollback -c rollback-role
   kubectl -n keycloak delete job keycloak-agentgateway-write-role-rollback
   ```

4. expect sanitized output with `"present":false`; then revert the three Git
   changes as required. Never restore the former boolean-only write policy while
   an operator shares the privileged OpenClaw runtime.

The rollback Job fails before mutation if it finds any unexpected user or group
assignment, so it cannot silently remove authority that GitOps did not create.

Official references:

- Keycloak service accounts and role scope intersection:
  <https://www.keycloak.org/docs/latest/server_admin/index.html>
- Keycloak Admin REST role mappings:
  <https://www.keycloak.org/docs-api/latest/rest-api/index.html>

## 8. Independent OpenClaw read-only clients

Prerequisite fields on the 1Password item `keycloak-next-openclaw-readonly`
(vault `k8s-pocharlies`):

- `ui_client_secret` for `openclaw-readonly-ui`;
- `cookie_secret` for the dedicated oauth2-proxy;
- `agentgateway_client_secret` for `openclaw-readonly-agentgateway`.

The `onepassword` store resolves each `remoteRef.key` as `<item>/<field label>`,
so the manifests use keys such as
`keycloak-next-openclaw-readonly/ui_client_secret`.

Generate all three outside logs and shell history. Do not reuse the admin
oauth2-proxy secret, its cookie secret, or `agentgateway-mcp` credentials.

After the AgentGateway signed write-role policy is live, sync infra and require:

```bash
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-openclaw-readonly-clients --timeout=300s
kubectl -n keycloak logs job/keycloak-openclaw-readonly-clients \
  -c reconcile-clients
kubectl -n keycloak rollout status \
  deployment/oauth2-proxy-openclaw-readonly --timeout=300s
```

The client Job log may contain client IDs, email and
`"write_role_present":false`; it must never contain a secret or JWT. Before
enabling the OpenClaw chart, mint an operator token through a protected helper
that does not print it and run the AgentGateway list-only smoke. Known write
tools must be absent, a synthetic direct write call must be denied and the
admin token must remain unchanged.

For state rollback, first disable/prune the OpenClaw read-only plane. While this
revision's ConfigMap still exists, apply
`manual/openclaw-readonly-clients-rollback-job.yaml`, inspect its sanitized
`"present":false` output, and only then revert the oauth2-proxy/client manifests.
The rollback intentionally does not touch the retained OpenClaw PVC or its CSI
crypto key. It also does not require either dedicated client secret or a healthy
operator account: after authenticating with the bootstrap administrator it
deletes only the two immutable dedicated client IDs and verifies both are gone.
This is deliberate incident behavior, including when the service client has
accidentally acquired `agentgateway-write`. Already minted JWTs remain valid
until their short expiry, so keep the read-only Ingress/Deployment disabled
through at least that interval.

## 9. Synapse SRE service identity

The private SRE routes use one dedicated confidential service client,
`synapse-sre-orchestrator`, and one non-composite realm role,
`synapse-sre-m2m`. Neither the general `agentgateway-mcp` client nor a human
operator receives this role. The client has only the explicit
`mcp.lan.e-dani.com` audience and `fullScopeAllowed=false`.

Seed a new random value in the 1Password item `agentgateway-prod`, field
`synapse_sre_orchestrator_client_secret` (rotate with
`op item edit agentgateway-prod --vault k8s-pocharlies synapse_sre_orchestrator_client_secret=...`;
inline `op item edit` updates only that field — the full-replacement caveat
applies to `--template` only); never reuse
an OpenClaw webhook, AgentGateway operator or oauth2-proxy secret. Keep
`SRE_M2M_ENABLED=false` while syncing this identity. The PostSync hook must
finish with sanitized output:

The first reconciliation must be a full Argo CD sync of the reviewed commit.
Argo CD deliberately skips hooks during a selective resource sync; do not
pre-apply the identity resources or create the reconciliation Job manually.

```bash
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-synapse-sre-client --timeout=300s
kubectl -n keycloak logs job/keycloak-synapse-sre-client -c reconcile-client
```

The reconciler verifies the minted token contains the exact `azp`, audience
and SRE realm role, rejects `agentgateway-write`, and fails if the SRE role is
effective for any other service account, user or group. Only after this check,
the private Synapse/OpenClaw backends and their negative authorization smokes
may the AgentGateway kill switch be enabled by a separate PR.

For rollback, first set the AgentGateway kill switch false and wait one token
lifetime. The emergency rollback Job is deliberately excluded from Kustomize;
it deletes only the immutable client and its now-unmapped realm role. Run it
only during an authorized incident while the versioned ConfigMap still exists,
then verify its sanitized `"present":false` result and remove the Job.

## 10. AgentGateway read roles and grants (INFRA-23 H2 / INFRA-44)

The gateway's read routes are enforced one route at a time (H4..H24), each
requiring its own realm role `agentgateway-read:<route>`. This section is the
grant phase: it must be live and verified before any route gains its
`require:` (grant first, enforce second — no legitimate client loses access).

The PostSync reconciler `agentgateway-read-grants-job.yaml` (sync wave 20, so
it lands before the openclaw-readonly reconciler in wave 21) owns the full
read matrix:

- Creates the 22 `agentgateway-read:<route>` realm roles (non-composite;
  INFRA-380 widened the matrix from 21 on 2026-10-13 with
  `agentgateway-read:plaud`).
- Grants them individually — never via groups (SC-44 C6): the
  `agentgateway-mcp` service account receives all 22; the
  `openclaw-readonly-agentgateway` service account receives its six reviewed
  routes (`synapse`, `synapse-tools`, `studio`, `gsc`,
  `plaud`, `skirmshop-plugins`). `synapse-sre-orchestrator`,
  `synapse-draft-orchestrator` and `company-metrics-agentgateway` receive
  none.
- Maps the same roles into each client's role scope so the grants travel in
  minted tokens without `fullScopeAllowed` (SC-100 defect 6 family). Since
  INFRA-45 (section 11) the `agentgateway-mcp` scope additionally carries
  `agentgateway-write` explicitly, and the client's `fullScopeAllowed` is
  owned as `false` by this reconciler.
- SC-6113 (20-11-2026, decision of Dani, owner of the bank `personal`): every
  Claude session reads `personal` too, so `agentgateway-read:hindsight-personal`
  rides the `agentgateway-mcp` plane (the JWT of the auth-proxy 127.0.0.1:8790
  of orca-atlantic-0 and company-0) — granted to its service account, mapped into its
  client scope and pinned in the exact minted token (`PERSONAL_READ_ROLE_NAME`)
  — but it is NOT a matrix role: this reconciler never creates it, never
  checks its holder set (owned by `agentgateway-hindsight-personal-grants`,
  wave 25, where the shared SA is a reviewed holder; section 22) and the
  rollback below leaves its grant and scope mapping in place. Withdrawing it is
  a reviewed change to both hooks plus removing that grant and mapping.
- Fails closed on any group mapping, any member outside the matrix, any
  composite role, any scope or grant entry outside the matrix, and any
  freshly minted token whose `realm_access.roles` is not exactly the measured
  set for the client's `fullScopeAllowed` state: 26 roles for
  `agentgateway-mcp` while the flag is true (the reviewed 23 including
  `agentgateway-write` plus the flattened `default-roles-edani` composites
  `default-roles-edani`, `offline_access` and `uma_authorization`, which pass
  the scope filter — measured 2026-09-12 as 25 with the 21-role matrix, INFRA-46)
  and exactly the reviewed
  23 once INFRA-45 has turned the flag off (section 11; the defaults do not
  travel with the flag off); 8 for `openclaw-readonly-agentgateway` including
  `cto-office-send` (7 until INFRA-380), measured 2026-09-12: with `fullScopeAllowed=false` the
  scope mapping filters the defaults out, so they must never appear there.

Check the hook result without printing any JWT or credential:

```bash
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-agentgateway-read-grants --timeout=2700s
kubectl -n keycloak logs job/keycloak-agentgateway-read-grants -c reconcile-read-grants
```

Expected sanitized output:

```json
{"reconciler":"agentgateway-read-grants","roles":22,"created":0,"grants_agentgateway_mcp":22,"grants_openclaw_agentgateway":7,"fullscope_allowed":false,"tokens_verified":true}
```

For state rollback (authorized incidents only, while the versioned ConfigMap
still exists), apply `manual/agentgateway-read-grants-rollback-job.yaml`. It
verifies every role's members are inside the reviewed matrix, then deletes the
22 roles — deleting a realm role cascades its service-account grants and
client scope mappings — and verifies nothing remains. Reverting Git alone
does not remove Keycloak state; the PostSync hook re-creates the matrix on
the next sync of a revision that still contains the reconciler. The
`agentgateway-write` role, its grant and its client scope mapping are NOT
touched by this Job (they predate the reconciler and carry write traffic while
`fullScopeAllowed=false`); to also restore the pre-INFRA-45 flag run the Job
in section 11. The two Jobs are order-independent.

## 11. AgentGateway fullScopeAllowed off (INFRA-23 H3 / INFRA-45)

`fullScopeAllowed` on `agentgateway-mcp` is now owned as `false`: the 23
token roles (`agentgateway-write` plus the 22 `agentgateway-read:<route>`)
travel exclusively through the client's explicit realm role scope. The same
wave-20 PostSync reconciler performs the change fail-closed, in this order:

1. Maps `agentgateway-write` into the client role scope (the service account
   has held the grant since the write-role reconciler; only the mapping was
   missing).
2. Mints a `client_credentials` token (audience `mcp.lan.e-dani.com`) and
   requires `realm_access.roles` to be exactly the measured 26 — the reviewed
   23 plus the three flattened realm defaults (`default-roles-edani`,
   `offline_access`, `uma_authorization`), which pass the scope filter while
   `fullScopeAllowed` is still true (INFRA-46 measurement) — BEFORE touching
   the flag: this proves the grants are intact before anything is removed.
3. Only then sets `fullScopeAllowed=false` and reads the flag back.
4. Mints again and requires exactly the reviewed 23 with the flag off — the
   roles now demonstrably travel through the client role scope alone, and the
   measured defaults are gone (they do not travel with the flag off).
5. If that post-flip token is off-matrix, the reconciler AUTO-RESTORES
   `fullScopeAllowed=true` before aborting: set, read back, and trusted only
   after a confirmation mint of the exact 26 again — the flip is the live step
   and the service account moves ~9465 requests per 4 h (measured baseline
   2026-09-12), so an abort must not leave its token broken. Only after the
   confirmed restoration does the hook fail. (When the flag was already false
   and the token is off-matrix, nothing is restored — that is drift or an
   attack, and the run fails closed without mutation.)
6. Asserts the matrix on every later run (scope = write+22, flag = false,
   final token = exact 23); anything outside aborts the hook.

Check the hook result (sanitized, no JWT):

```bash
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-agentgateway-read-grants --timeout=2700s
kubectl -n keycloak logs job/keycloak-agentgateway-read-grants -c reconcile-read-grants
```

Positive traffic control (the point of the change is that nothing breaks):
the `agentgateway-mcp` service account must keep moving its usual volume
through the gateway. Via Loki (same pipeline as INFRA-43, retention 168h):

```bash
kubectl -n monitoring port-forward svc/loki-gateway 3100:80 &
curl -sG "http://127.0.0.1:3100/loki/api/v1/query" \
  --data-urlencode 'query=sum(count_over_time({namespace="agentgateway"} |= "jwt.sub=2379d025-dfb6-433e-bd02-0f2aa9a5ae75" [4h]))'
# per-status: append e.g. |= "http.status=200" before [4h]
```

Compare the 4 h count before and after the sync (baseline measured
2026-09-12: 9465/4 h) and the status histogram: a mass of 401/403 after the
flip means roles stopped travelling and the rollback below applies.

Rollback honesty: `git revert` of the INFRA-45 commit alone does NOT restore
`fullScopeAllowed=true` — Keycloak state is not versioned, and while the
reconciler is in the tree its PostSync hook re-asserts `false`. During an
authorized incident, apply `manual/agentgateway-fullscope-rollback-job.yaml`
(excluded from Kustomize, same pattern as the grants rollback): it sets the
flag back to `true`, reads it back, mints a token and fails closed if the
roles fall outside the reviewed 23 plus the three measured defaults — with
the flag restored the fully intact token is the exact 26; `agentgateway-write`
plus the defaults is the accepted floor if the read grants were already
rolled back. Pair it with the `git revert`; until the revert syncs, the next
PostSync flips the flag back to `false`. Expected sanitized output:

```json
{"reconciler":"agentgateway-read-grants","mode":"fullscope-rollback","fullscope_allowed_agentgateway_mcp":true,"tokens_verified":true}
```

## 12. Chat service identity (`chat-agentgateway`)

Open WebUI at `chat.e-dani.com` reaches AgentGateway through an
`agentgateway-auth-proxy` sidecar that mints client-credentials tokens as
`chat-agentgateway`. The token carries the six reviewed domain roles
`agentgateway-write:` `gsc`, `hermes`, `media`, `social`, `synapse` and
`workspace` (created by the domain-roles hook, sync-wave 19); the umbrella
`agentgateway-write` is forbidden. Contract v2 (2026-09-17): the set was
`:media` alone while only `/studio` went through the sidecar; it grew when every
MCP tool server of the chat moved onto the sidecar and stopped carrying a
hand-pasted umbrella token.

**Before merging** the commit that adds this identity, seed the client secret;
without it the ExternalSecret never materializes and the PostSync hook pod
sits in `CreateContainerConfigError` until the sync fails:

```bash
# SC-490 (Vault -> 1Password): the ExternalSecret reads the 1Password item
# agentgateway-prod (vault k8s-pocharlies) via ClusterSecretStore "onepassword".
# `op item edit` touches only the named field, so the sibling tokens on the
# item are untouched. The field does not exist in the item yet (verified read
# 17-09): this seeding is the prerequisite, and the ExternalSecret stays
# Ready=False until it lands.
op item edit agentgateway-prod \
  chat_agentgateway_client_secret="$(openssl rand -base64 36)" \
  --vault k8s-pocharlies
```

The first reconciliation must be a full Argo CD sync (hooks are skipped on a
selective resource sync). Expected sanitized output:

```bash
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-chat-agentgateway-client --timeout=300s
kubectl -n keycloak logs job/keycloak-chat-agentgateway-client -c reconcile-client
# {"client_id":"chat-agentgateway","realm_roles":"agentgateway-write:gsc agentgateway-write:hermes agentgateway-write:media agentgateway-write:social agentgateway-write:synapse agentgateway-write:workspace","present":true,"exclusive_service_account":true}
```

On the next sync the domain-roles hook reports `"human_assigned":false` with one
service-account grant per reviewed role; any other holder of one of the six, or
this service account on a domain role outside the set, fails that hook and
therefore the whole sync.

The chat Deployment consumes the same Vault property through its own
ExternalSecret (in `dgx-infra`, `k8s/apps/chat`), so rotating the secret is one
`kv patch` followed by a sync here and a restart of the chat pod.

For rollback, apply `manual/chat-agentgateway-client-rollback-job.yaml` during
an authorized incident while the versioned ConfigMap still exists. It deletes
only the client (and with it the service account and its role grant) and
retains `agentgateway-write:media`; verify
`"client_present":false,"role_retained":true` and remove the Job.

## 13. AgentGateway MCP access token TTL (INFRA-187)

`agentgateway-mcp-token-ttl-job.yaml` (sync-wave 24, PostSync) owns exactly
one client attribute: `attributes."access.token.lifespan"` of
`agentgateway-mcp`, reconciled to **3600 s**. Before INFRA-187 the client
carried a 2592000 s (30 d) override (measured 2026-09-19), which let a stale
pre-grant token of the local `agentgateway-auth-proxy` keep authenticating
for days against the gated AgentGateway routes (INFRA-138/INFRA-139); with
1 h the proxy's own refresh (`expires_in − 60 s`) bounds how long any token
of this client can live. Roles, scope mappings, the secret and every other
attribute stay owned by the other reconcilers — this hook only verifies the
identity flags (`enabled`, `serviceAccountsEnabled`, `fullScopeAllowed`,
`standardFlowEnabled`) did not move across its write.

The attribute key contains dots, so `kcadm -s` cannot address it (it would
build nested paths); the hook read-modify-writes the full client document
with exactly the one value changed and fails closed if the override
attribute is absent (then the realm default applies — shorter, the safe
direction).

```bash
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-agentgateway-mcp-token-ttl --timeout=900s
kubectl -n keycloak logs job/keycloak-agentgateway-mcp-token-ttl -c reconcile-token-ttl
# {"client_id":"agentgateway-mcp","access_token_lifespan":"3600","previous":"2592000","in_sync":true}
# steady state: {"client_id":"agentgateway-mcp","access_token_lifespan":"3600","in_sync":true}
```

Rollback is a plain git revert: the target value lives in the script, so the
next PostSync restores the reverted TTL; no manual rollback Job is shipped.
Tokens minted before the change keep their old expiry — consumers that cache
tokens (the auth-proxy) must be restarted once to pick up the new lifespan.

## 14. AgentGateway roles→token smoke (INFRA-248)

`agentgateway-token-smoke-job.yaml` is a read-only PostSync hook in sync wave
26 — after every identity reconciler, so a failed smoke never holds one back.
It proves one rule for every gateway client without copying any role matrix:
the `realm_access.roles` of a freshly minted token equal the service
account's effective realm roles within the client's effective realm scope.

- Mints `chat-agentgateway`, `company-metrics-agentgateway` and the negative
  subject `cloudblue` (its service account holds only `default-roles-edani`;
  the smoke fails if it ever gains an `agentgateway-*` role, so the negative
  is re-chosen instead of passing silently).
- Does NOT mint `agentgateway-mcp` / `openclaw-readonly-agentgateway`: the
  section 10 reconciler mints and asserts them exactly in wave 20 (ruling
  C-5). Those two and the public `agentgateway-social-mcp` are checked by
  config: `fullScopeAllowed`, the `roles` default client scope and the realm
  scope mappings.
- Asserts the realm `roles` client scope maps realm roles to
  `realm_access.roles` in the access token.
- Secrets reach kcadm through `KC_CLI_PASSWORD` / `KC_CLI_CLIENT_SECRET`,
  never argv; only role names are logged. No realm mutation, so no rollback.

Evidence (one JSON line per client, then `"result":"PASS"`; the Job is kept
24 h):

```sh
kubectl logs -n keycloak job/keycloak-agentgateway-token-smoke
kubectl logs -n keycloak job/keycloak-agentgateway-read-grants   # agentgateway-mcp / openclaw tokens
```

## 15. Realm drift sweep (`keycloak-role-drift`, INFRA-250)

**Triaje (SC-5217):** antes de tratar una ejecución roja del drift como
problema del realm, comprobar si el sync está bloqueado:
`kubectl get jobs -n keycloak --sort-by=.metadata.creationTimestamp | grep -i failed`
y el estado de la app `k8s-infra` en ArgoCD. Un hook PostSync fallido
(wave 22) bloquea los jobs wave-24 que crean las identidades declaradas
en `PRINCIPALS.md`: el drift es el síntoma, no la causa. Instancia
conocida (SC-5217, 10/11): PUT del mapper sin `id` en el cuerpo →
HTTP 500; arreglado en k8s-infra#487.

The rule that keeps this sweep green (SC-4414, forma operativa SC-5171): la
emisión de cualquier client, rol o principal del realm edani ocurre dentro del
job reconciler de la PR que lo declara — la llamada a la Admin API ocurre
dentro del job, nunca en una consola interactiva antes del merge. security
emite la credencial del client en 1Password (vault `k8s-pocharlies`), el
ExternalSecret del job la monta y kcadm la consume: el job es el único emisor
(patrón `synapse-sre-client.yaml` y hermanos: credencial montada por
ExternalSecret, kcadm dentro del job, wave PostSync). La creación interactiva
por consola queda reservada a revocaciones de emergencia de security,
declaradas en la PR siguiente en menos de 24 h. The CI guard is
`tests/test_keycloak_rbac_grant_declaration_contract.py`; a grant applied by
Admin API before its declaration merged is what makes this CronJob red.

The auditor secret is the 1Password item `keycloak-rbac-auditor` (vault
`k8s-pocharlies`, field `password`), created headless with the ESO service
account and a value generated by `op` (never on argv, never printed). To
rotate it, regenerate the field and let the next sync push it:

```bash
# on the x86, token of the ESO 1Password service account in the environment only
OP_SERVICE_ACCOUNT_TOKEN="$(kubectl -n external-secrets-operator get secret \
  onepassword-service-account -o jsonpath='{.data.token}' | base64 -d)" \
  op item edit keycloak-rbac-auditor --vault k8s-pocharlies \
  --generate-password=40,letters,digits >/dev/null
kubectl -n keycloak annotate externalsecret keycloak-rbac-auditor \
  force-sync="$(date +%s)" --overwrite
# then an ArgoCD sync of k8s-infra re-runs the PostSync, which sets the new secret
```

Reconciler evidence after a sync (C-4 of the INFRA-219 architecture is the
two `probe` lines):

```bash
kubectl -n keycloak wait --for=condition=complete job/keycloak-rbac-auditor-client --timeout=900s
kubectl -n keycloak logs job/keycloak-rbac-auditor-client
# {"client_id":"keycloak-rbac-auditor","probe":"read-client-secret","denied":true,"status":"403"}
# {"client_id":"keycloak-rbac-auditor","probe":"post-role-mapping","denied":true,"status":"403"}
# {"client_id":"keycloak-rbac-auditor","management_roles":"query-groups,query-users,view-realm,view-users","present":true,"exact":true}
```

Run the sweep now instead of waiting for the next quarter hour:

```bash
kubectl create job -n keycloak --from=cronjob/keycloak-role-drift keycloak-role-drift-manual-1
kubectl -n keycloak wait --for=condition=complete job/keycloak-role-drift-manual-1 --timeout=600s
kubectl -n keycloak logs job/keycloak-role-drift-manual-1
# SKIP: client_uuids (<N>) no comprobado contra el realm (--skip-client-uuid-check)
# OK: <N> roles en catálogo, 0 sin catalogar, 0 catalogados inexistentes
# OK: <N> principals, 0 sin dueño
kubectl -n keycloak delete job keycloak-role-drift-manual-1
```

A red run prints one `DRIFT:` line per finding (exit 1) — e.g.
`DRIFT: qa-con-rol@e-dani.com tiene agentgateway-read:gsc no declarada` —
or `ERROR:` (exit 2: token, network, a catalog that breaks its contract).
Fix the realm or declare the change in `ROLES.yaml` / `PRINCIPALS.md` by PR;
the next run clears `K8sCronJobFailed` on its own.

The `SKIP:` line is expected: the auditor has no `view-clients`, so the sweep
translates client-role composites with `ROLES.yaml` `client_uuids` and does
not re-check that map (INFRA-253). A recreated client shows up as
`DRIFT: ... rol de cliente uuid:<id>/...`; re-measure the map with
`verify-role-catalog.py` run locally without the flag (netrc auth, see README).

## 16. Human write grant (`agentgateway-write` → `me@e-dani.com`, OWU-80)

`agentgateway-write-grant-daniel-job.yaml` (PostSync wave 25) maps the global
write role directly onto the human user of Daniel, pinned by subject
`e51253a7-c137-4c6c-9fb9-af9cecd3b147`. **Merge gate (binding security
condition, OWU-28 nota-security-owu28.md (b)):** the grant must not reach prod
before the ProForma guard extension of OWU-77 is merged in
`k8s-agentgateway-pocharlies` and deployed (ArgoCD `agentgateway-mcp` Synced
with that commit). Order: guard → grant; the CTO governs it.

Steady state after sync:

```bash
kubectl -n keycloak logs job/keycloak-agentgateway-write-grant-daniel -c reconcile-write-grant-daniel
# {"realm":"edani","role":"agentgateway-write","user_id":"e51253a7-c137-4c6c-9fb9-af9cecd3b147","username":"me@e-dani.com","present":true,"changed":true}
```

The hook never creates users or the role: an absent subject or an absent role
fails the job loud. `agentgateway-write-role.sh` tolerates exactly this holder
and fails on any other; `ROLES.yaml` and `PRINCIPALS.md` declare it (the drift
sweep of section 15 is the backstop — expect at most one transient `DRIFT:`
between the sync start and wave 25 completing).

### State rollback

Apply the manual rollback Job (excluded from Kustomize). It removes ONLY the
human mapping; the role and the service-account grant stay. Do this BEFORE
`manual/agentgateway-write-role-rollback-job.yaml` (section 7), which refuses
to delete the role while the human grant exists:

```bash
kubectl apply -f platform/keycloak-next/manual/agentgateway-write-grant-daniel-rollback-job.yaml
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-agentgateway-write-grant-daniel-rollback --timeout=300s
kubectl -n keycloak logs job/keycloak-agentgateway-write-grant-daniel-rollback -c rollback-write-grant-daniel
# {"realm":"edani","role":"agentgateway-write","user_id":"e51253a7-c137-4c6c-9fb9-af9cecd3b147","username":"me@e-dani.com","present":false,"changed":true}
kubectl -n keycloak delete job keycloak-agentgateway-write-grant-daniel-rollback
```

Rollback honesty: while `agentgateway-write-grant-daniel-job.yaml` stays in
Kustomize, the next PostSync re-applies the mapping — the manual Job above
removes the role only until that sync (which is also how a rolled-back grant
comes back, with no git change). To remove the grant permanently, git revert
the commit owning the reconciler Job, so the hook is gone before the next
sync; the same revert retires the `ROLES.yaml` / `PRINCIPALS.md`
declarations. Restore it afterwards by reverting that revert.


## 17. Write fixture user (`qa-write-sin-vinculo@e-dani.com`, OWU-28-g)

`agentgateway-write-fixture-user-job.yaml` (PostSync wave 25) owns the reverse
C2 fixture: the human user `qa-write-sin-vinculo@e-dani.com` exists, enabled,
with the realm role `agentgateway-write`, **no groups** and **no entry** in
`atlassian-identity-bindings` (fail-closed by absence in the shim). Its
password lives only in 1Password (vault `k8s-pocharlies`, item
`keycloak-next-qa-write-sin-vinculo`, fields `username` and `password`) and is
re-applied to Keycloak on every sync via the ExternalSecret
`agentgateway-write-fixture-user-credentials` — so a manual password reset in
Keycloak is drift and gets fixed by the next sync, not the other way round.
The `agentgateway-write-role.sh` exclusivity audit tolerates exactly this
second human (by exact username) besides Daniel; its role rollback refuses to
run while the fixture mapping exists (section 7).

Steady state after sync:

```bash
kubectl -n keycloak logs job/keycloak-agentgateway-write-fixture-user -c reconcile-write-fixture-user
# {"realm":"edani","role":"agentgateway-write","username":"qa-write-sin-vinculo@e-dani.com","user_id":"<minted-by-keycloak>","present":true,"created":false,"changed":false}
```

### Scripted login for QA (C2 reverse, no browser)

Authorization code + PKCE (S256) through the public client
`agentgateway-chat-mcp` — no secret, no `directAccessGrants`, so the flow is
the redirect dance: GET the auth URL (login form), POST the form with the
credentials, read the `code` from the `Location` header WITHOUT following the
redirect, then exchange at the token endpoint with the verifier:

```bash
BASE=https://auth-next.e-dani.com/realms/edani
REDIR='https://chat.e-dani.com/oauth/clients/mcp:chat-atlassian/callback'
# credentials: 1Password item keycloak-next-qa-write-sin-vinculo (vault
# k8s-pocharlies, fields username and password). The fixture has NO required
# actions and carries firstName/lastName (the hook sets them, OWU-76), so the
# form is the plain password page and no profile page follows it.
VERIFIER="$(openssl rand -hex 32)"
CHALLENGE="$(printf '%s' "$VERIFIER" | openssl dgst -binary -sha256 | openssl base64 -A | tr '+/' '-_' | tr -d '=')"
J="$(mktemp)"; ENC="$(printf '%s' "$REDIR" | sed 's|/|%2F|g; s|:|%3A|g')"
PAGE=$(curl -s -c "$J" "${BASE}/protocol/openid-connect/auth?response_type=code&client_id=agentgateway-chat-mcp&redirect_uri=${ENC}&scope=openid&code_challenge=${CHALLENGE}&code_challenge_method=S256")
ACTION=$(printf '%s' "$PAGE" | sed -n 's/.*<form[^>]*action="\([^"]*\)".*/\1/p' | head -n1)
EXEC=$(printf '%s' "$PAGE" | sed -n 's/.*<input[^>]*name="execution"[^>]*value="\([^"]*\)".*/\1/p' | head -n1)
LOC=$(curl -s -b "$J" -c "$J" -o /dev/null -D - "$ACTION" \
  --data-urlencode "username=${USER}" --data-urlencode "password=${PASS}" \
  --data-urlencode "execution=${EXEC}" --data-urlencode "authenticate=")
CODE=$(printf '%s' "$LOC" | sed -n 's/^[Ll]ocation:.*[?&]code=\([^&]*\).*/\1/p' | tr -d '\r' | head -n1)
curl -s "${BASE}/protocol/openid-connect/token" \
  -d grant_type=authorization_code -d client_id=agentgateway-chat-mcp \
  -d "code=${CODE}" -d "code_verifier=${VERIFIER}" --data-urlencode "redirect_uri=${REDIR}"
```

The access token must carry `realm_access.roles ∋ agentgateway-write`; its
`sub` must NOT appear in `kubectl get cm -n atlassian-mcp
atlassian-identity-bindings -o yaml`. `jira_create_issue` via
`/chat-atlassian` then returns the shim's 403 (that is the point of the
fixture); reads work.

### Password rotation

Edit the `password` field of the 1Password item, then force-sync ONLY this
ExternalSecret (`argocd`/ESO `force-sync` per the store comment — never
`rollout restart` ESO, never annotate the store: 1Password quota). The next
PostSync (or an immediate Job re-run) applies it to Keycloak.

### State rollback

Apply the manual rollback Job (excluded from Kustomize). It removes ONLY the
fixture's mapping of `agentgateway-write` and DISABLES the user; the role,
the service-account grant and Daniel's grant stay. Do this BEFORE
`manual/agentgateway-write-role-rollback-job.yaml` (section 7), which refuses
to delete the role while the fixture mapping exists:

```bash
kubectl apply -f platform/keycloak-next/manual/agentgateway-write-fixture-user-rollback-job.yaml
kubectl -n keycloak wait --for=condition=complete \
  job/keycloak-agentgateway-write-fixture-user-rollback --timeout=300s
kubectl -n keycloak logs job/keycloak-agentgateway-write-fixture-user-rollback -c rollback-write-fixture-user
# {"realm":"edani","role":"agentgateway-write","username":"qa-write-sin-vinculo@e-dani.com","user_id":"<id>","present":false,"created":false,"changed":true}
kubectl -n keycloak delete job keycloak-agentgateway-write-fixture-user-rollback
```

Rollback honesty: while `agentgateway-write-fixture-user-job.yaml` stays in
Kustomize, the next PostSync re-creates/re-enables the user and re-applies the
grant and password. To retire the fixture permanently (OWU-28 close), git
revert the commit owning the reconciler Job, mark the `PRINCIPALS.md` entry
`retirada-propuesta`, and delete the 1Password item; deleting the user from
the realm itself remains a CTO decision.

## 18. Hermes `enviar` identity (`hermes-enviar`, INFRA-676) — RETIRED (SC-7662, 10-12-2026)

Retired with the Hermes profiles (SC-7652): the client, its PostSync
(`hermes-enviar-client.yaml`), its 1Password items and the five secretaria
identities were revoked by security on 10-12-2026; `workspace-envio` and
`workspace-borrador` remain as inert roles. Everything below is history.

`hermes-enviar-client.yaml` (PostSync, sync-wave 24) reconciles the confidential
client of the Hermes `enviar` plugin, the only identity that sends or deletes
Gmail drafts through AgentGateway `/workspace`. Its service account holds
exactly two realm roles, `agentgateway-read:workspace` (owned by the read-grants
hook, whose holder allowlist reviews it) and `agentgateway-write:workspace-envio`
(created by the domain-roles hook, wave 19, which fails the sync if anyone else
holds it). `agentgateway-write:workspace-borrador` is created in the same hook;
its only reviewed holder is `secretaria-skirmshop` (draft-only, granted by the
secretaria identity process once the gateway narrowing of `:workspace` has
propagated). The client has no interactive flow and no redirect URI,
`fullScopeAllowed=false`, the `aud-mcp` audience mapper (`mcp.lan.e-dani.com`;
without it the gateway answers 401 InvalidAudience) and the hook ends by
minting a token and requiring exactly the two roles and the audience, and
rejecting the bare `agentgateway-write`.

**Order (fixed by the architect):** k8s-agentgateway-pocharlies#186 (the
gateway rules that need these roles) merged and propagated → this change →
INFRA-677 (the `hermes-enviar` identity binding in the gateway) →
k8s-openclaw-qwen36-pocharlies#564 (plugin and chart). The first reconciliation
must be a full Argo CD sync (hooks are skipped on a selective resource sync).
Expect at most a few transient `keycloak-role-drift` `DRIFT:` runs between the
sync start and wave 24 completing (the catalog names two roles and a principal
the realm does not have yet); it must be green again on the first run after
the hooks. Merging the `secretaria-skirmshop` pair of `workspace-borrador`
opens a second, longer window: from that sync until the INFRA-494 process
grants the role, `keycloak-role-drift` gives `DRIFT:` every 15 minutes (the
catalog names a holder the realm does not have yet) and `K8sCronJobFailed`
alerts Telegram. Grant the role right after the domain-roles hook has synced
(wave 19) and the next run clears it. The order cannot be reversed: granting
before the merge fails that hook (`assigned to a user; dedicated-client rollout
is not ready`).

```bash
kubectl -n keycloak logs job/keycloak-hermes-enviar-client -c reconcile-client
# {"client_id":"hermes-enviar","realm_roles":"agentgateway-read:workspace agentgateway-write:workspace-envio","present":true,"fullscope_allowed":false,"token_verified":true}
```

### Seeding the client secret (after the first sync)

The hook never touches the secret: Keycloak generates it when the client is
created, and the hook only reads it (GET, never rotating) to mint the
verification token. Once the client exists, a devops step copies it to the
1Password item `hermes-kc-enviar`, field `client_secret`, in the vault of the
five `hermes-kc-secretaria*` items (Connect form: item title + field), from
where the ExternalSecret `hermes-kc-secretarias` (k8s-openclaw-qwen36-pocharlies,
added by #564) carries it to Hermes. Rules for the step: read
`clients/<uuid>/client-secret` through the admin API as the `keycloak-admin`
skill describes (netrc `0600`, never argv), write it straight into a `0600`
template for `op item create --template`, delete the template, and never echo
the value, set `-x` or paste it into a ticket or a transcript. Do it **before**
#564 merges, so its ExternalSecret finds the item on its first reconcile. A
later rotation is a `rotacion-semanal` item, not an on-the-spot job.

### State rollback

Apply `manual/hermes-enviar-client-rollback-job.yaml` (excluded from Kustomize).
It deletes only the client (and with it the service account and both grants);
both roles stay, owned by their hooks. Verify
`"client_present":false,"roles_retained":true`, remove the Job, and, in the same
PR that stops the reconciler, drop the `ROLES.yaml` grantees and the
`PRINCIPALS.md` entry. While `hermes-enviar-client.yaml` stays in Kustomize the
next PostSync recreates the client with a NEW secret, so also retire the
1Password item through the weekly rotation session.

## 19. Postia case agent identities (`correo-agente-lectura`, `correo-ejecutor`, DGX-1218)

`correo-agente-clients.yaml` (two PostSync Jobs, sync-wave 24) reconciles the
two confidential clients of the Postia case agent with one script,
`scripts/correo-agente-client.sh`, whose reviewed role set is fixed per
`CLIENT_ID`; the flow itself is `keycloak-scoped-client-lib.sh`, shared with
the retired `hermes-enviar` (SC-7662):

- `correo-agente-lectura`: `agentgateway-read:` `picqer`, `shopify`,
  `shopify-admin`, `skirmshop-plugins`, `workspace`, and no `agentgateway-write*`
  at all (security condition 3 of DGX-1209).
- `correo-ejecutor`: `agentgateway-write:correo-ejecutor` (created by the
  domain-roles hook, wave 19, which fails the sync if anyone else holds it) and
  `agentgateway-read:shopify-admin` (the `/shopify-admin` route gate). Never the
  bare `agentgateway-write`.

The read roles' holder allowlists (read-grants hook, wave 20) review both
service accounts. Same hardening as section 18: service account only,
`fullScopeAllowed=false`, `aud-mcp`, exact minted token.

**Order:** k8s-agentgateway-pocharlies#221 (the per-tool rules that need
`agentgateway-write:correo-ejecutor`) merged → this change, by a full Argo CD
sync → secrets to 1Password (below) → the `/workspace` identity binding of
`service-account-correo-agente-lectura` (its `sub` only exists after this sync;
security 37075: only the core's mailboxes, in the same GitOps change as the
mailbox) → the receiver on the x86 (DGX-1218 PR-1/PR-3). Expect transient
`keycloak-role-drift` `DRIFT:` runs until wave 24 finishes.

```bash
kubectl -n keycloak logs job/keycloak-correo-agente-lectura-client -c reconcile-client
kubectl -n keycloak logs job/keycloak-correo-ejecutor-client -c reconcile-client
# {"client_id":"correo-ejecutor","realm_roles":"agentgateway-read:shopify-admin agentgateway-write:correo-ejecutor","present":true,"fullscope_allowed":false,"token_verified":true}
```

### Seeding the client secrets (after the first sync)

Same rules as section 18: the hook never touches the secrets. Once the clients
exist, a devops step copies each one to 1Password (`llavero`), items
`correo-kc-agente-lectura` and `correo-kc-ejecutor`, field `client_secret`,
reading `clients/<uuid>/client-secret` through the admin API (netrc `0600`,
never argv, never echoed). The receiver on the x86 reads them by reference.

### State rollback

Run the reconciler with `MODE=rollback` and the client's `CLIENT_ID` (same pod
spec as the Job, as in section 18). It deletes the client and its grants; the
roles stay. Then drop the `ROLES.yaml` grantees and the `PRINCIPALS.md` entry in
the PR that removes the Job, and retire the 1Password item through the weekly
rotation session.

## 20. ROPC test client `dani-login-test` (OWU-75, OWU-28 P1, ruling OWU-100)

The reconciler `agentgateway-dani-login-client-job.yaml` (PostSync wave 25,
`scripts/agentgateway-dani-login-client.sh`) owns the confidential ROPC test
client `dani-login-test` (realm `edani`): direct access grants on, every other
flow off, no redirect URIs, `fullScopeAllowed=false`, TTL 900 s with refresh
tokens off (OWU-100 condition 3), the audience mapper `aud-mcp` to
`mcp.lan.e-dani.com`, and a realm scope mapping that EMITS exactly
`agentgateway-write` (it concedes nothing; the role belongs to
`agentgateway-write-role.sh`). It exists so QA can exchange Daniel's password
for a short-lived token and measure C1, C2 positive and C4 of OWU-28 live. The
client has no service account, so it is absent from `PRINCIPALS.md` and
`ROLES.yaml` by design (permanent drift otherwise).

Two ExternalSecrets, never one (the lesson of #231):

- `agentgateway-dani-login-client-secret` ← 1Password item
  `keycloak-next-dani-login-test`, field `client_secret` (vault
  `k8s-pocharlies`). Seeded by `security` BEFORE the merge; the reconciler
  re-applies it on every sync (Keycloak == vault). If the item goes missing the
  ExternalSecret errors and the Job fails closed — repair now (force-sync), not
  a rotation.
- `agentgateway-dani-login-password` ← item `keycloak-next-dani-login`, field
  `password`. Seeded ONLY with Daniel's own gesture (consent registered in
  OWU-100). Until then this ExternalSecret reports error and the Secret is
  absent: expected state, not an incident. Nothing in the PostSync path
  references it, so the k8s-infra sync stays green regardless. QA's scripted
  ROPC exchange (OWU-28 P2) reads this Secret at measurement time and logs the
  token out afterwards.

### State rollback

Apply `manual/agentgateway-dani-login-client-rollback-job.yaml` (excluded from
Kustomize). It deletes ONLY the client — the role, its holders, every other
client and both ExternalSecrets stay untouched (OWU-100 condition 4) — and
needs no credential of its own. Verify `"client_id":"dani-login-test",
"present":false`, remove the Job. To restore, git revert the commit owning the
reconciler and let the next PostSync re-apply it. While the manifest stays in
Kustomize the next PostSync recreates the client with the secret of item A, so
retire item A through the weekly rotation session only when the reconciler is
also retired.


## 21. Human delete-gate grant (`photos-confirm-delete` → `me@e-dani.com`, INFRA-402)

`photos-confirm-delete-grant-daniel-job.yaml` (PostSync wave 25) is the human
half of the gestor-de-fotos delete gate (architect ruling G1, epic INFRA-379).
It owns EXACTLY TWO IdP facts: the realm role `photos-confirm-delete` (realm
`edani`) and its direct mapping onto the human user of Daniel, pinned by subject
`e51253a7-c137-4c6c-9fb9-af9cecd3b147` (username `me@e-dani.com`, cross-checked
at runtime). Unlike the write grant of section 16, this hook CREATES its role
(there is no other owner for it) but never creates or edits users: an absent
subject fails the job loud. The role is the only principal that EXECUTES a
`photos_delete` proposal on the `/photos` route — the gateway stamps the verified
JWT's realm roles into `x-photos-roles` (k8s-agentgateway-pocharlies#247) and the
backend is fail-closed (header absent or empty ⇒ the agent only PROPOSES). The
route role `agentgateway-read:photos` is a different fact, owned by the read-grants
matrix (section on `agentgateway-read-grants`); this hook must never carry it, and
the human role must never enter that matrix (granting it to the shared plane would
let agents delete).

Steady state after sync:

```bash
kubectl -n keycloak logs job/keycloak-photos-confirm-delete-grant-daniel -c reconcile-photos-confirm-delete-grant-daniel
# {"realm":"edani","role":"photos-confirm-delete","user_id":"e51253a7-c137-4c6c-9fb9-af9cecd3b147","username":"me@e-dani.com","present":true,"changed":true}
```

`ROLES.yaml` and `PRINCIPALS.md` declare the grant (the drift sweep of section 15
is the backstop — expect at most one transient `DRIFT:` between the sync start and
wave 25 completing).

### State rollback

Apply `manual/photos-confirm-delete-grant-daniel-rollback-job.yaml` (excluded from
Kustomize). It removes ONLY the human mapping; the role stays (ROLES.yaml: ninguna
entrada se borra). While `photos-confirm-delete-grant-daniel-job.yaml` stays in
Kustomize the next PostSync re-applies the mapping; to retire the grant
permanently, git revert the commit owning the reconciler (which also retires the
`ROLES.yaml` / `PRINCIPALS.md` declarations) and let the next sync drop it.

## 22. Hindsight read identities (`socialmedia-hindsight` + the five of Nova + `synapse-hindsight-personal`, SC-4304 S6 / INFRA-1245 / SC-5237)

`hindsight-reader-clients.yaml` (eight PostSync Jobs, sync-wave 24) reconciles the
read-only Hindsight identities with `scripts/hindsight-reader-client.sh`, whose
reviewed role set is fixed per `CLIENT_ID`; the flow is
`keycloak-scoped-client-lib.sh`, shared with `correo-agente`:

- `socialmedia-hindsight`: `agentgateway-read:hindsight-personal` only — the
  whatsappmcp mcp-server (ns whatsapp-mcp) semantic message search over the
  conversation memory it already retains into bank `personal`.
- `synapse-hindsight-personal`: `agentgateway-read:hindsight-personal` only —
  synapse-adapter-brain-summary (ns synapse): `brain.summarize` of tenant
  family reads bank `personal` through the fixed MCP route of
  `synapse_shared.hindsight_reader` (synapse#337), by security's verdict
  SC-5237 (10-11-2026), which lifts the fail-closed containment the SC-4304
  manifest set until «autorización expresa de security»; the reader is
  read-only by construction (Literal URL and client_id, no tenant key, no
  write plane) and the consumer mounts its own ExternalSecret (k8s-synapse PR)
  once this identity exists and the secret is in 1Password.
- the five read-only identities of Nova (the voice agent, ns `nova`), granted by
  security's verdict INFRA-1248 (INFRA-1245, 10-11-2026), each with ONLY its own
  read role and nothing from the write family (verdict C2):
  `nova-hindsight-tienda` (`agentgateway-read:hindsight-tienda`),
  `nova-hindsight-claude-personal` (`:hindsight-claude-personal`),
  `nova-hindsight-personal` (`:hindsight-personal`),
  `nova-hindsight-cloudblue` (`:hindsight-cloudblue`) and `nova-atlassian`
  (`agentgateway-read:atlassian`, its Jira/Confluence reads). The verdict's
  binding condition C1 lives in Nova, not in Keycloak: while the session
  carries the bank profile, no model outside the cluster runs the turn
  (k8s-nova-pocharlies#40) — which is what admits `tienda` and what satisfies
  `cloudblue`'s provider restriction (Anthropic/local).

One principal per (service, bank): a leaked credential opens exactly one bank.
Ownership of each grant (verdict C4 — a grant whose holder-set owner does not
review it gets revoked): every wave-24 Job grants its reviewed role to its own
service account (`run_scoped_client` → `ensure_role_mapping`), and —
`agentgateway-read:hindsight-personal` is created by security (SC-4051) and its
complete direct holder set is owned by the wave-25 hook
`agentgateway-hindsight-personal-grants`, whose reviewed set includes
`service-account-socialmedia-hindsight`,
`service-account-nova-hindsight-personal` (and, since SC-6113, the shared
`service-account-agentgateway-mcp`, whose grant and client scope mapping the
wave-20 `agentgateway-read-grants` writes, section 10): without that entry the
hook would revoke the grant on every sync; — `hindsight-tienda`,
`hindsight-claude-personal` and `atlassian` are shared route roles owned by the
wave-20 hook `agentgateway-read-grants`, which widens the holder ALLOWLIST of
each one for the Nova service account (SC-699/INFRA-477 precedent) so its
exclusivity assertion accepts it on the next sync; — `hindsight-cloudblue` has
no holder-set reconciler at all (INFRA-974 left it out of the matrix on
purpose; its first holder `service-account-agentgateway-mac-cb` was manual): the
wave-24 Job grants it and nothing revokes it, declared in `ROLES.yaml`.

Refused on 05-11-2026 (security, SC-4304 S6): `jarvis-hindsight` and
`synapse-hindsight-tienda` are NOT provisioned. `tienda` holds customer orders
and customer email with personal data: the voice plane (jarvis/Alexa) does not
read it (Alexa's TTS sends the spoken text to Amazon, and a hostile customer
email would reach the voice agent through the bank), and synapse-tools-mcp
`lookup_supplier_history` reads Skirmbooks, not a bank. The sentence «a future
reader of `tienda` needs its own security verdict and, first, a bank without
customer personal data» is SUPERSEDED FOR NOVA by security's verdict INFRA-1248
(10-11-2026): no bank without personal data is demanded — what is demanded is
that the data never leaves the cluster (C1, k8s-nova-pocharlies#40), and Nova's
TTS and STT are local, so the Amazon leg of the refusal does not exist here.
The 05-11 verdict STILL STANDS for jarvis/Alexa.

### Secret hand-off (security, after the first sync)

Keycloak generates the secret on creation. `security` copies it into the
1Password item `agentgateway-prod` (vault `k8s-pocharlies`), field
`socialmedia_hindsight_client_secret` and, for the five Nova identities,
`nova_hindsight_tienda_client_secret`,
`nova_hindsight_claude_personal_client_secret`,
`nova_hindsight_personal_client_secret`,
`nova_hindsight_cloudblue_client_secret`, `nova_atlassian_client_secret` and,
for synapse, `synapse_hindsight_personal_client_secret` — never printed, never
committed. The consumer mounts its own ExternalSecret
against the same field (Connect form, `key: agentgateway-prod`,
`property: <field>`), same idiom as the chat and synapse-sre clients; Nova's
ExternalSecret (`nova-herramientas`, ns `nova`) is its own PR in
k8s-nova-pocharlies, merged once these clients exist. Rotation (weekly session,
not on the spot): new value in 1Password, set it on the client through the admin
API, force-sync the consumer ExternalSecret.

INFRA-2037: `orca-secretaria-agentgateway` holds `agentgateway-read:hindsight-alpha` and `agentgateway-read:hindsight-secretaria`,
two private roles this hook creates itself. Security copies the generated secret to
the 1Password item `orca-secretaria-agentgateway`, field `KC_CLIENT_SECRET`.

## 23. Skirmbooks QA fixture user (`qa@e-dani.com`, SKIRM-494)

`skirmbooks-qa-fixture-user-job.yaml` (PostSync wave 25) owns the QA fixture
of the skirmbooks web: the human user `qa@e-dani.com` exists, enabled, with
the password of its 1Password item (vault `k8s-pocharlies`, item
`keycloak-next-qa`, field `password`, written by `security` — precedent
`keycloak-next-qa-owu95`, OWU-116) and member of `/skirmbooks-users`, the
only group `oauth2-proxy-skirmbooks` lets through. Without this membership
the proxy answers 403 and the web of the fiscal software cannot be validated
(SKIRM-484 C3). The group itself is owned by `skirmbooks-sso.sh` (wave 21);
this hook refuses to create it.

The gestoria side needs nothing from here: `qa@e-dani.com` is nominal in
`gestoria_identity` since migration 0096 of skirmbooks-gestoria-src (applied:
status `active`, tenant `skirmshop` role `owner`), so the SSO login passes
`requireTenantRole`. If the login ever answers `no_principal`/`no_tenants`,
the row is the gestoria repo's fact, not this hook's.

Steady state after sync:

```bash
kubectl -n keycloak logs job/keycloak-skirmbooks-qa-fixture-user -c reconcile-skirmbooks-qa-fixture-user
# {"realm":"edani","group":"/skirmbooks-users","username":"qa@e-dani.com","user_id":"<minted-by-keycloak>","present":true,"created":false,"changed":false}
```

Login: `https://skirmbooks.e-dani.com` → Keycloak (`prompt=login`, so the
skirmbooks session is independent of the dashboard's). Credentials: 1Password
item `keycloak-next-qa` (fields `username` and `password`). The fixture has
no required actions and carries firstName/lastName (the hook sets them,
OWU-76), so the form is the plain password page.

Rotation (weekly session, not on the spot): edit the `password` field of the
item, force-sync the ExternalSecret `skirmbooks-qa-fixture-user-credentials`
(or just wait for the next sync — the hook re-applies on every sync).
Retirement: run the hook with `MODE=rollback` (removes the membership and
disables the user; deleting a principal is the CTO's decision).

## 24. orca-pods test instance identity (`orca-pods-test-agentgateway`, INFRA-1748)

`orca-pods-test-agentgateway-client.yaml` (one PostSync Job, sync-wave 24)
reconciles the AgentGateway identity of the orca-pods TEST instance (ns
`orca-pods-test`, chart `pocharlies-org/orca-pods`) with
`scripts/orca-pods-test-agentgateway-client.sh` on the shared flow of
`keycloak-scoped-client-lib.sh` (section 19). Security's verdict of 13-12-2026:
its own client instead of the shared `agentgateway-mcp` secret, so the test
instance rotates and is revoked without touching production. Reviewed set: the
28 reads of the agentgateway-read-grants matrix (its holder allowlist reviews
the account in `ORCA_PODS_TEST_READ_ROLE_NAMES`) plus
`agentgateway-read:hindsight-personal` (SC-6113; reviewed by the wave-25 hook
`agentgateway-hindsight-personal-grants`). No `agentgateway-write*`.

Secret: Keycloak generates it when the client is created. After the first sync,
security copies it (admin API `clients/<uuid>/client-secret`, never argv) to the
1Password item `orca-pods-test-agentgateway`, field `KC_CLIENT_SECRET` (vault
`k8s-pocharlies`), which the orca-pods chart's ExternalSecret reads for the
auth-proxy sidecar of each workspace pod. Until then the sidecar gets
`invalid_client` on every token mint (loud, not silent).

Retirement: run the hook with `MODE=rollback` (deletes the client and its
service account; the roles stay, owned by their hooks), then drop the entries
from `ROLES.yaml`, `PRINCIPALS.md` and both allowlists in the same PR.

## 25. orca-pods production instance identity (`orca-atlantic-pods-agentgateway`, INFRA-1776)

`orca-atlantic-pods-agentgateway-client.yaml` (one PostSync Job, sync-wave 24)
reconciles the AgentGateway identity of the orca-pods PRODUCTION instance (ns
`orca`, chart `pocharlies-org/orca-pods`) with
`scripts/orca-atlantic-pods-agentgateway-client.sh` on the shared flow of
`keycloak-scoped-client-lib.sh` (section 19). Security's verdict of 16-12-2026
(INFRA-1776, comment 70703): its own client instead of the shared
`agentgateway-mcp` secret, with the same grants as the test instance (section
24), so the production instance rotates and is revoked without touching the rest
of the platform. Reviewed set: the 28 reads of the agentgateway-read-grants
matrix (its holder allowlist reviews the account in
`ORCA_ATLANTIC_PODS_READ_ROLE_NAMES`) plus `agentgateway-read:hindsight-personal`
(SC-6113; reviewed by the wave-25 hook `agentgateway-hindsight-personal-grants`).
No `agentgateway-write*`.

Secret: Keycloak generates it when the client is created. After the first sync,
security copies it (admin API `clients/<uuid>/client-secret`, never argv) to the
1Password item `orca-atlantic-pods-agentgateway`, field `KC_CLIENT_SECRET` (vault
`k8s-pocharlies`), which the orca-pods chart's ExternalSecret reads for the
auth-proxy sidecar of each workspace pod. Until then the sidecar gets
`invalid_client` on every token mint (loud, not silent).

Retirement: run the hook with `MODE=rollback` (deletes the client and its
service account; the roles stay, owned by their hooks), then drop the entries
from `ROLES.yaml`, `PRINCIPALS.md` and both allowlists in the same PR.

## 26. Google signs in existing users only, 30 days of events (INFRA-1984)

`google-broker-link-only-job.yaml` (PostSync, sync-wave 24) runs
`scripts/google-broker-link-only.sh` on the realm `edani`:

- Flow `first broker login auto-link`: `Review Profile` DISABLED (its form let
  a Google account without a surname type another user's e-mail and be linked
  to that user), `Detect existing broker user` REQUIRED,
  `Automatically set existing user` REQUIRED, `Create User If Unique` DISABLED.
  An unknown Google address gets an error page and creates no user. Adding a
  person: `PRINCIPALS.md`, "Adding a new person".
- IdP `google`: `filteredByClaim` on `email_verified=true`, as in the per-web
  realms; a Google account with an unverified e-mail is refused, linked or not.
- Event store: sign-ups, identity links and logins (Google ones carry
  `identity_provider=google`) kept 30 days; admin events (no details) kept 30
  days, which is where a user created by a reconciler shows up. Read them in the
  admin console (realm settings, Events) or at `admin/realms/edani/events` and
  `/admin-events`.

The job log prints the flow before and after (kept one day):

```bash
kubectl -n keycloak logs job/keycloak-google-broker-link-only
```

Rollback: git revert plus `manual/google-broker-link-only-rollback-job.yaml`
(flow back to the two ALTERNATIVE executions, `email_verified` filter and
event store off). Emergencies
only: it reopens user creation. `Review Profile` stays DISABLED.
