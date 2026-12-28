# Principals of realm `edani` (INFRA-219 C4)

Every user and service account of the realm `edani`, each with a named owner
(a person or a role of the company), the source that owner is based on, its
purpose, the realm roles it holds and its status. The contract is the single
json block at the end of this file; `scripts/verify-principals.py` reads it
with `kc_rbac.load_json_block` and compares it with the live realm. The table
below is a reading aid generated from that block — when they disagree, the
block wins.

Measured against the live realm on 2026-09-24: 9 users + 10 service accounts
= **19 principals** (the 16 of 2026-09-23 plus the three OWU-27 clients
`claude-sessions-norol`, `-other`, `-test`, created by admin API outside this
repo). INFRA-250 adds the 20th, `service-account-keycloak-rbac-auditor`,
created by its own PostSync (`keycloak-rbac-auditor-client.yaml`) in the same
sync that ships this entry. INFRA-477 adds the 21st,
`service-account-jarvis-echo`, the client the INFRA-411 session had created
by hand on 2026-10-03 (the process error that made `keycloak-role-drift`
fail): adopted, not recreated, by its own PostSync
(`jarvis-echo-client.yaml`), so its service-account sub keeps matching the
AgentGateway identity bindings approved in k8s-agentgateway-pocharlies#170.

SC-2005 closed the drift of 2026-10-06: measured against the live realm
that day, 12 users + 18 service accounts = **30 principals** — the 21 above
plus the five service accounts of the Hermes secretaria profiles
(`service-account-hermes-secretaria*`, INFRA-494), the Atlassian probe
`service-account-atlassian-mcp-probe` (SC-1834) and the users
`staticduo@gmail.com` (INFRA-383 M1B), `correo@e-dani.com` (SC-1958)
and `qa-sso-test` (INFRA-561), all created outside this repo and
adopted here without being recreated.

SC-7662 (10-12-2026) retired the six Hermes principals — the five
`service-account-hermes-secretaria*` profiles (INFRA-494) and
`service-account-hermes-enviar` (INFRA-676) — with the Hermes secretaria
profiles and the `enviar` plugin (SC-7652): their Keycloak clients were revoked
by security and their 1Password items archived; the realm no longer holds
them. `agentgateway-write:workspace-envio` and `:workspace-borrador` remain
declared as inert roles.

SC-2522 adopts the 33rd, `dom.greco@alphalinkcrossfit.com`: a human user the
realm gained on 2026-10-16 at 12:36 UTC through the admin API (self-registration
is off), with no attributes, no realm roles beyond `default-roles-edani` and no
reference in any repo of the platform. No session of the company claims it, so
it enters as `origen-desconocido` under Dani (operador), the way
`daniel.ibanez@cloudblue.com` did. If it turns out to be a stray fixture, its
retirement goes through the CTO as always.

DGX-1218 (PR-2 of epic DGX-1209) adds the 34th and 35th,
`service-account-correo-agente-lectura` and `service-account-correo-ejecutor`,
the read identity and the executor of the Postia case agent. Like
`hermes-enviar` they are NOT adopted: their PostSync
(`correo-agente-clients.yaml`) creates them in the same sync that ships these
entries, and `keycloak-role-drift` reports them until the hooks finish.

SC-1282 (2026-10-27) adopts the 37th, `service-account-analisis`: the M2M
identity of the analysis platform (the six reviewers of SC-2956), created by
`security` through the admin API in SC-2967 — its
`agentgateway-write:compania-propuestas` with the verdict of SC-2963 — with no
GitOps declaration: the same process error `agentgateway-write:compania`
committed in SC-2522. Adopted as it arrived, measured against the live realm
on 2026-10-27; the six roles it holds are catalogued in `ROLES.yaml` in the
same PR, and `keycloak-role-drift` clears on its first run after the sync.

OWU-116 (S1 de OWU-95, 2026-11-03) adds the 38th and 39th,
`qa-owu95@e-dani.com` and `service-account-openwebui-ios-owui`: the human
fixture of the native app's bearer route on chat.e-dani.com (group
`/edani-users`, no direct realm role; it must sign in once through the web —
the OWUI token exchange does not auto-register, OWU-115) and the service
account derived from the confidential client `openwebui-ios-owui`, the
identity Open WebUI uses to validate the user's token (userinfo /
introspection) in that exchange (no realm role beyond the default). Like
`hermes-enviar` they are NOT adopted: their PostSync
(`openwebui-ios-client.yaml`) creates them in the same sync that ships this
entry, so until those hooks finish `keycloak-role-drift` reports them; it
clears on the first run after, with no action.

SC-4304 S6 (02-11-2026, narrowed 05-11-2026) adds the 40th,
`service-account-socialmedia-hindsight`: the read-only Hindsight identity of the
whatsappmcp semantic message search (bank `personal`), by security's verdict on
the epic's S6. Like `hermes-enviar` and `correo-agente` it is NOT adopted: its
PostSync (`hindsight-reader-clients.yaml`, `scripts/hindsight-reader-client.sh`)
creates it in the same sync that ships this entry, and `keycloak-role-drift`
reports it until the hook finishes. Security's re-ruling of 05-11-2026 on the
other two identities this PR first carried: `jarvis-hindsight` (voice plane,
bank `tienda`) is REFUSED, because `tienda` holds customer orders and customer
email with personal data that the voice surface would read aloud through Amazon
and that a hostile customer email could use to steer the voice agent; and
`synapse-hindsight-tienda` is dropped, because `lookup_supplier_history` now
reads Skirmbooks (SC-4304 comment 47013) and needs no bank at all. This PR was
never merged, so the hook never ran and neither client exists to revoke.

INFRA-1189 (05-11-2026, Request de la sesión tech-lead de INFRA-218) adds the
41st, `service-account-agentgateway-smoke-operator`: the read-only fixture of
the AgentGateway write-role smoke (`scripts/smoke-write-role.sh`, C7 of epic
INFRA-218) — the OPERATOR_TOKEN shape, exactly `agentgateway-read:social` and
`agentgateway-read:workspace` with no write role, which no other principal of
the realm holds. Like `hermes-enviar` and `correo-agente` it is NOT adopted:
its PostSync (`agentgateway-smoke-operator-client.yaml`) creates it in the same
sync that ships this entry, and `keycloak-role-drift` reports it until the
hook finishes.

INFRA-1245 (10-11-2026, security's verdict INFRA-1248) adds the 42nd through
the 46th, `service-account-nova-hindsight-tienda`,
`service-account-nova-hindsight-claude-personal`,
`service-account-nova-hindsight-personal`,
`service-account-nova-hindsight-cloudblue` and `service-account-nova-atlassian`:
the five read-only identities of Nova (the voice agent, ns nova), one per bank
plus the Jira/Confluence reads, each holding exactly its own route role and
nothing from the write family (verdict C2). Like `hermes-enviar`,
`correo-agente` and `socialmedia-hindsight` they are NOT adopted: their
PostSync (`hindsight-reader-clients.yaml`, `scripts/hindsight-reader-client.sh`)
creates them in the same sync that ships these entries, and
`keycloak-role-drift` reports them until the hook finishes. The verdict's
binding condition C1 lives in Nova, not in Keycloak: while the session carries
the bank profile, no model outside the cluster runs the turn
(k8s-nova-pocharlies#40) — which is what admits `tienda` (customer orders and
email with personal data: the RUNBOOK §22 demand of a bank without PII is
superseded for Nova by the verdict; what is demanded is that the PII never
leaves the cluster) and what satisfies `cloudblue`'s declared provider
restriction (Anthropic/local). Nova's TTS and STT are local
(omnivoice-tts / stt-turbo): the Amazon leg that refused `jarvis-hindsight` on
05-11 does not exist here, and that refusal STILL STANDS for jarvis/Alexa. The
identity-binding of `service-account-nova-atlassian` on the gateway side goes
in the k8s-agentgateway config PR (precedent jarvis-echo,
k8s-agentgateway-pocharlies#170).

SC-5237 (10-11-2026, security's verdict on the Request opened by the IT session
of SC-5224) adds the 47th, `service-account-synapse-hindsight-personal`: the
dedicated read-only identity of synapse-adapter-brain-summary (ns synapse).
`brain.summarize` of tenant family reads bank `personal` through the fixed MCP
route of `synapse_shared.hindsight_reader` (synapse#337); the reader is
read-only by construction (Literal URL and client_id, no tenant key, no write
plane) and the credential opens exactly that bank. Security's verdict lifts
the fail-closed containment the SC-4304 manifest set until «autorización
expresa de security» (SC-4823 Done alone did not); Dani's 03-11 decision bounds
the human readers, not dedicated service identities (precedent
socialmedia-hindsight, nova-hindsight-personal). Like the other readers it is
NOT adopted: its PostSync (`hindsight-reader-clients.yaml`,
`scripts/hindsight-reader-client.sh`) creates it in the same sync that ships
this entry, and `keycloak-role-drift` reports it until the hook finishes.

INFRA-1741 (11-12-2026, hallazgo de security SC-7760) adds the 44th entry of
the block, `agent-jake@e-dani.com`: the identity of the agents' shared Chrome
on dgx.e-dani.com. Until today that browser signed in as `me@e-dani.com` with
`puede_operar: true` (measured 11-12-2026), so every agent driving it wrote
panel commands under the operator's own identity. The new principal holds the
group `/dashboard-viewers` and nothing else — oauth2-proxy admits it to READ
the panel (oauth2-proxy.yaml, allowed_groups) and the panel's write guards
(`/edani-admins`, `/company-operator`) refuse it — with no realm role beyond
the default, and its PostSync (`agent-jake-user-job.yaml`) removes it from
`/company-operator` if it ever entered that group. Like `hermes-enviar` it is
NOT adopted: the hook creates it in the same sync that ships this entry, and
`keycloak-role-drift` reports it until the hook finishes. The 1Password item
`keycloak-next-agent-jake` is security's, written before the merge.

INFRA-1748 (13-12-2026, security's verdict on INFRA-1748) adds
`service-account-orca-pods-test-agentgateway`: the AgentGateway identity of the
orca-pods TEST instance (ns `orca-pods-test`, chart `pocharlies-org/orca-pods`).
The Claude sessions of its workspace pods reach the MCP routes through the
vendored auth-proxy sidecar with this client instead of the shared
`agentgateway-mcp` secret, so rotating or revoking the test instance never
touches production. It holds the 28 reads of the agentgateway-read-grants
matrix plus `agentgateway-read:hindsight-personal` (SC-6113) and no
`agentgateway-write*`. Like the smoke fixture it is NOT adopted: its PostSync
(`orca-pods-test-agentgateway-client.yaml`) creates it in the same sync that
ships this entry, and `keycloak-role-drift` reports it until the hook finishes.
Security copies the Keycloak-generated secret to the 1Password item
`orca-pods-test-agentgateway` after the first sync.

INFRA-1776 (16-12-2026, security's verdict on INFRA-1776, comment 70703) adds
`service-account-orca-atlantic-pods-agentgateway`: the AgentGateway identity of
the orca-pods PRODUCTION instance (ns `orca`, chart `pocharlies-org/orca-pods`),
with the same grants as the test instance above. The Claude sessions of its
workspace pods reach the MCP routes through the vendored auth-proxy sidecar with
this client instead of the shared `agentgateway-mcp` secret, so rotating or
revoking the production instance never touches the rest of the platform. It
holds the 28 reads of the agentgateway-read-grants matrix plus
`agentgateway-read:hindsight-personal` (SC-6113) and no `agentgateway-write*`.
Like the test instance it is NOT adopted: its PostSync
(`orca-atlantic-pods-agentgateway-client.yaml`) creates it in the same sync that
ships this entry, and `keycloak-role-drift` reports it until the hook finishes.
Security copies the Keycloak-generated secret to the 1Password item
`orca-atlantic-pods-agentgateway` after the first sync.

## Rules

- **One entry per live principal, and no entry without one.** A new user or
  client lands here (and in the `grantees` of `ROLES.yaml`, at least
  `default-roles-edani`) in the same PR that creates it.
- **`owner` is never empty.** A person (`Dani (operador)`, `Leila`) or a role
  of the company (`DevOps`, `QA`). `source` names the epic, ticket or document
  the owner is based on. With no such source the owner is `Dani (operador)`
  and `flags` carries `origen-desconocido`.
- **`realm_roles` is exactly what `ROLES.yaml` grants the principal**
  (`grantees`, direct grants only). The live grants are checked by
  `verify-role-catalog.py`; this file only mirrors the catalog.
- **`status`** is `activo` or `retirada-propuesta`. A proposed retirement
  carries `retirement_reason`. It is only a proposal: nobody deletes a user or
  a client from the realm without the CTO's decision (INFRA-219 plan). When a
  principal is actually removed, its entry leaves this file and its grantees
  leave `ROLES.yaml` in the same PR.
- `type` is `sa` (then `client` is the Keycloak clientId and the username is
  `service-account-<client>`) or `humano` (`client: null`).

## Adding a new person (INFRA-1984)

The Google button signs in users that already exist in the realm and creates
none: an unknown address gets an error page ("User … does not exist"). A person
is added before their first login, by one PR:

1. Their entry in this file (table and json block), with a named owner, and
   their grants in `ROLES.yaml` if they need any role.
2. The PostSync reconciler of that PR that creates them in the realm — never by
   hand in the console (SC-4414/SC-5171): `username` and `email` equal to the
   exact address of their Google account, `emailVerified=true`, `enabled=true`,
   plus the groups they need. No password and no identity link: the first
   Google login matches the e-mail and links it.

Measured on 24-12-2026, before the change: 18 human users, all of them listed
below; 7 carry a Google link and never go through this flow again.

## The two pending principals of SC-100 / SC-320

SC-320 (alias SC-100, cto-office-mcp) left two of the three principals of
criterion 6 of SC-44 without their `cto-office-send` grant: *el usuario main*
and *la SA propia del agente de operaciones*. Both are identified and hold it
today (measured 2026-09-24, `ROLES.yaml`): `me@e-dani.com` and
`service-account-synapse-sre-orchestrator`. Both stay `activo` with an owner.

## Proposed retirements (CTO decision; nothing is deleted)

| principal | reason |
|---|---|
| `qa-sin-rol@e-dani.com` | Fixture of SC-479 / SC-665 (Done); no open criterion uses it (the C5 drift test uses `qa-con-rol`). |
| `service-account-claude-sessions-norol` | Fixture of the OWU-27 live verification (Done); no manifest or reconciler references it. |
| `service-account-claude-sessions-other` | Same, OWU-27 ownership-403 fixture. |
| `service-account-claude-sessions-test` | Same, OWU-27 happy-path fixture; retiring it also changes the grantees of `claude-sessions` and `agentgateway-read/write:claude-sessions`. |

## Inventory

| principal | type | owner | status | purpose |
|---|---|---|---|---|
| `agent-jake@e-dani.com` | humano | sre/IT | activo | Identidad del Chrome compartido de los agentes en dgx.e-dani.com (INFRA-1741, hallazgo SC-7760): hasta hoy ese navegador entraba como me@e-dani.com (operador, puede_operar true). Grupo /dashboard-viewers y nada más — lee el panel, no escribe mandos; sin roles directos, y el hook lo quita de /company-operator si estuviera. Alta, contraseña y membresía por GitOps (agent-jake-user-job.yaml + ítem 1Password keycloak-next-agent-jake, lo escribe security). |
| `correo@e-dani.com` | humano | Dani (operador) | activo | Cuenta de correo de la org Claude Team E-dani («E-dani Correo»); su login a claude.ai pasa por el SSO de este realm. Sin roles propios. |
| `daniel.ibanez@alphalinkcrossfit.com` | humano | Dani (operador) | activo | Cuenta Google de Dani (Alphalink). SSO del realm y usuario de las sesiones de Claude nacidas del chat (OWU-27). |
| `daniel.ibanez@cloudblue.com` | humano | Dani (operador) (origen-desconocido) | activo | Cuenta Google de trabajo de Dani (CloudBlue); SSO del realm, sin roles propios. |
| `dom.greco@alphalinkcrossfit.com` | humano | Dani (operador) (origen-desconocido) | activo | Usuario de origen desconocido (alta por API de admin el 16-10, SC-2522); sin atributos ni roles propios. |
| `info@e-dani.com` | humano | Dani (operador) | activo | Buzón del negocio (Skirmshop Spain); SSO del realm, grupos edani-operators y skirmbooks-users. |
| `lays84.mv@gmail.com` | humano | Leila | activo | Cuenta Google de Leila; SSO del realm (grupo edani-users), su buzón en /workspace, la lectura de /social concedida el 30-10 (SC-1144 C4, SC-3805) y la lectura de la memoria personal de Hindsight concedida el 03-11 por decisión de Dani (SC-4304 S6). |
| `me@e-dani.com` | humano | Dani (operador) | activo | Usuario principal del operador; admin del realm por grupos, cto-office-send para /cto-office, el write global agentgateway-write concedido por OWU-80, la lectura de /social concedida el 30-10 (SC-1144 C4, SC-3805), la lectura de la memoria personal de Hindsight concedida el 03-11 por decisión de Dani (SC-4304 S6), el gate de borrado photos-confirm-delete (INFRA-402) y la lectura de /photos del token de su app photos-ios (INFRA-1180). Además agentgateway-write:chat-navegador (DGX-2616). |
| `pocharlies@gmail.com` | humano | Dani (operador) | activo | Cuenta Google de administración de la plataforma (Plataforma Admin); grupos edani-admins y company-operator. |
| `qa-con-rol@e-dani.com` | humano | QA | activo | Usuario de prueba autenticado CON el grupo company-operator; fixture de la prueba de drift de C5 (INFRA-219) y del mando del panel (INFRA-1736 C4: un mando escrito con esta identidad debe llegar al ConfigMap sin tocar el SSO de Dani). Alta, contraseña (ítem 1Password keycloak-next-qa-con-rol, lo escribe security) y membresía por GitOps (qa-con-rol-fixture-user-job.yaml, patrón SC-7504). Además está en /edani-operators, que no concede ese Job: se mantiene para la QA de producción (DGX-2622). |
| `qa-sin-rol@e-dani.com` | humano | QA | retirada-propuesta | Usuario de prueba autenticado SIN company-operator, para el 403 del backend de company.e-dani.com. |
| `qa-write-sin-vinculo@e-dani.com` | humano | QA | activo | Fixture C2 reverso de OWU-28-g: usuario de prueba CON agentgateway-write, SIN grupos y SIN entrada en atlassian-identity-bindings; login scriptado PKCE por el cliente público agentgateway-chat-mcp. Su alta y contraseña las posee GitOps (agentgateway-write-fixture-user.sh + ítem 1Password); retirada propuesta al cerrar la épica. |
| `qa-owu95@e-dani.com` | humano | QA | activo | Fixture de OWU-116 (S1 de OWU-95): usuaria de la ruta bearer de la app nativa en chat.e-dani.com; grupo /edani-users, con agentgateway-write:chat-navegador, que usa DGX-2616 (retirarla antes rompe su Job de keycloak-next). Alta y contraseña por GitOps (openwebui-ios-client.sh + ítem 1Password keycloak-next-qa-owu95, lo escribe security); entra una vez por la web antes de probar (el exchange no auto-registra); no retirar mientras la use DGX-2616. |
| `qa-sso-test` | humano | QA | activo | Usuario de prueba de QA para cadenas SSO con TOTP; grupo edani-operators; con agentgateway-read:photos (INFRA-1522: segundo usuario humano de la app nativa photos-ios, para que QA valide la app y bench_search.py; sin photos-confirm-delete: QA solo propone borrados). Concesión por GitOps (photos-read-grant-qa-job, wave 25). |
| `qa-admin@e-dani.com` | humano | QA | activo | Fixture de SC-7504 (DGX-1950): cuenta QA que entra en las rutas de escritura del panel (POST /api/cron/run, /api/connectors/restart/{name}) — grupo /edani-admins, el único que admite la guarda ESCRITURA_CLUSTER en el borde y en el backend; sin roles directos (hoy qa-con-rol recibe 403, esta debe recibir 200). Alta, contraseña y retirada por GitOps (qa-admin-fixture-user-job.yaml + ítem 1Password keycloak-next-qa-admin, lo escribe security). |
| `qa@e-dani.com` | humano | QA | activo | Fixture de SKIRM-494 (criterio 3 de SKIRM-484): cuenta QA que entra en la web de Skirmbooks (skirmbooks.e-dani.com); grupo /skirmbooks-users, sin roles directos. Ya nominal en gestoria_identity (migración 0096: tenant skirmshop, rol owner). Alta, contraseña y retirada por GitOps (skirmbooks-qa-fixture-user.sh + ítem 1Password keycloak-next-qa, lo escribe security). |
| `staticduo@gmail.com` | humano | Dani (operador) | activo | Jordi Ibáñez Fernández (staticduo), colaborador externo de las épicas Browser Harness (INFRA-383/INFRA-413): su principal para gobernar por Keycloak sus propios browsers en sus hosts. Sin roles en este realm. |
| `uriel` | humano | Dani (operador) | activo | Cuenta del cliente externo Uriel Productions (info@urielproductions.com) para la propuesta viva uriel.e-dani.com. |
| `service-account-agentgateway-mac-cb` | sa | Dani (operador) | activo | client_credentials del Mac CloudBlue para /hindsight-cloudblue (banco CloudBlue, solo lectura; contenido solo Anthropic/local). Client manual, declarado en INFRA-974. |
| `service-account-agentgateway-mcp` | sa | DevOps | activo | Plano MCP de AgentGateway: las 27 lecturas agentgateway-read:* de la matriz (SC-4051: + hindsight-claude-personal; INFRA-402: + photos), agentgateway-read:hindsight-personal fuera de la matriz (SC-6113, decisión de Dani 20-11-2026: todas las sesiones de Claude consultan también el banco `personal`; deja sin efecto para este SA la regla de SC-4051 que lo excluía), agentgateway-write y el rol de ruta agentgateway-write:nova (INFRA-1224). |
| `service-account-agentgateway-smoke-operator` | sa | DevOps | activo | Fixture de solo lectura del smoke de la frontera de escritura del AgentGateway (INFRA-1189, C7 de la épica INFRA-218): el OPERATOR_TOKEN de `scripts/smoke-write-role.sh` — exactamente agentgateway-read:social y agentgateway-read:workspace y ningún agentgateway-write*. Creado por su PostSync, nunca a mano. |
| `service-account-atlassian-mcp-probe` | sa | DevOps | activo | Sonda de round-trip MCP del plano Atlassian: llama a la ruta /atlassian-probe (única herramienta jira_get_issue) con agentgateway-read:atlassian. |
| `service-account-chat-agentgateway` | sa | DevOps | activo | Identidad del chat (/studio) ante AgentGateway: los seis agentgateway-write:<dominio> de su superficie mas el rol de ruta agentgateway-read:studio (SC-699). Desde SC-4304 S6 no lee la memoria personal: perdió el grant de SC-4051 para cerrar la vía del sidecar (veredicto security 03-11-2026). |
| `service-account-claude-sessions-norol` | sa | QA | retirada-propuesta | Client de prueba SIN el rol claude-sessions: el 403 de /claude-sessions. |
| `service-account-claude-sessions-other` | sa | QA | retirada-propuesta | Segundo sub con claude-sessions: el 403 de propiedad entre sesiones de otro usuario. |
| `service-account-claude-sessions-test` | sa | QA | retirada-propuesta | Client de prueba con claude-sessions y agentgateway-read/write:claude-sessions: el camino feliz de /claude-sessions. |
| `service-account-cloudblue` | sa | Dani (operador) (origen-desconocido) | activo | client_credentials con el que CloudBlue llama a litellm.e-dani.com (team_id=cloudblue, aud=litellm). |
| `service-account-company-metrics-agentgateway` | sa | DevOps | activo | Consumidor MCP de las métricas de la compañía; porta company-metrics-read. |
| `service-account-correo-agente-lectura` | sa | DevOps | activo | Identidad de lectura del agente de casos de Postia ante AgentGateway: los agentgateway-read:<ruta> de sus perfiles (picqer, shopify, shopify-admin, skirmshop-plugins, workspace) y ningún agentgateway-write*. (DGX-1218) |
| `service-account-correo-ejecutor` | sa | DevOps | activo | Ejecutor de las acciones aprobadas de los casos de Postia: agentgateway-write:correo-ejecutor (order_shipping_line_replace, order_returnable_lines_get, return_create, labels_pickup_create) y agentgateway-read:shopify-admin para pasar la puerta de la ruta. Nunca el agentgateway-write pelado ni otro dominio. (DGX-1218) |
| `service-account-jarvis-echo` | sa | DevOps | activo | Identidad M2M de la skill de Alexa jarvis-alexa: lectura del calendario de la Agenda del Echo Show por AgentGateway /workspace con agentgateway-read:workspace; sin ningún write (INFRA-477). |
| `service-account-keycloak-rbac-auditor` | sa | DevOps | activo | Auditor de solo lectura del realm para el CronJob keycloak-role-drift (view-realm, view-users, query-users, query-groups de realm-management; sin view-clients ni manage-*). |
| `service-account-nova-atlassian` | sa | DevOps | activo | Identidad de Nova (el agente de voz, ns nova) ante AgentGateway: sus lecturas de Jira/Confluence por /atlassian (jira_get_issue, jira_search, confluence_search, confluence_get_page) y, desde INFRA-1493, sus tres escrituras de Jira (jira_add_comment, jira_edit_comment, jira_create_issue) con el rol acotado agentgateway-write:atlassian-nova (veredicto INFRA-1396 enmendado por INFRA-1493; enmienda a C2 de INFRA-1248). Exactamente agentgateway-read:atlassian y agentgateway-write:atlassian-nova, nunca el write pelado (abriría las 40 escrituras de la ruta). Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-nova-hindsight-claude-personal` | sa | DevOps | activo | Identidad de solo lectura de Nova (el agente de voz, ns nova) ante AgentGateway: búsqueda semántica del banco `claude-personal` por /hindsight-claude-personal. Exactamente agentgateway-read:hindsight-claude-personal y ningún agentgateway-write (veredicto INFRA-1248; C1: con banco cargado ningún modelo fuera del clúster corre el turno, k8s-nova-pocharlies#40). Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-nova-hindsight-cloudblue` | sa | DevOps | activo | Identidad de solo lectura de Nova (el agente de voz, ns nova) ante AgentGateway: banco `cloudblue` por /hindsight-cloudblue. Exactamente agentgateway-read:hindsight-cloudblue y ningún agentgateway-write (veredicto INFRA-1248; su C1 satisface la restricción de proveedor del rol: Anthropic/local, nunca OpenAI/Alibaba). Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-nova-hindsight-personal` | sa | DevOps | activo | Identidad de solo lectura de Nova (el agente de voz, ns nova) ante AgentGateway: banco `personal` por /hindsight-personal en sus propias llamadas (la decisión de Dani del 03-11 acota los lectores humanos, no las identidades de servicio dedicadas). Exactamente agentgateway-read:hindsight-personal y ningún agentgateway-write (veredicto INFRA-1248; C1, k8s-nova-pocharlies#40). Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-nova-hindsight-tienda` | sa | DevOps | activo | Identidad de solo lectura de Nova (el agente de voz, ns nova) ante AgentGateway: banco `tienda` por /hindsight-tienda (veredicto INFRA-1248: la PII de clientes no sale del clúster — C1, k8s-nova-pocharlies#40 — y el TTS/STT de Nova son locales; la denegación del 05-11 sigue en pie para jarvis/Alexa). Exactamente agentgateway-read:hindsight-tienda y ningún agentgateway-write. Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-openclaw-readonly-agentgateway` | sa | DevOps | activo | Identidad de solo lectura de OpenClaw ante AgentGateway, más cto-office-send. |
| `service-account-openwebui-ios-owui` | sa | DevOps | activo | SA derivada del cliente confidencial `openwebui-ios-owui` (OWU-116, S1 de OWU-95): la identidad con la que Open WebUI se autentica ante Keycloak para validar el token del usuario (userinfo/introspección) en el exchange nativo de la app. Sin roles de realm. |
| `service-account-orca-atlantic-pods-agentgateway` | sa | DevOps | activo | Identidad de la instancia de producción de orca-pods (ns orca) ante AgentGateway: las 28 lecturas de la matriz agentgateway-read-grants más agentgateway-read:hindsight-personal y ningún agentgateway-write*. Creada por su PostSync, nunca a mano. (INFRA-1776) |
| `service-account-orca-secretaria-agentgateway` | sa | DevOps | activo | Identidad de solo lectura de la mesa secretaria ante AgentGateway: sus bancos `secretaria` y `alpha` de Hindsight. Exactamente `agentgateway-read:hindsight-alpha` y `agentgateway-read:hindsight-secretaria` (INFRA-2037, veredicto de security). Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-orca-pods-test-agentgateway` | sa | DevOps | activo | Identidad de la instancia de prueba de orca-pods (ns orca-pods-test) ante AgentGateway: las 28 lecturas de la matriz agentgateway-read-grants más agentgateway-read:hindsight-personal y ningún agentgateway-write*. Creada por su PostSync, nunca a mano. (INFRA-1748) |
| `service-account-synapse-draft-orchestrator` | sa | DevOps | activo | M2M de los borradores de Synapse; porta synapse-draft-m2m. |
| `service-account-synapse-hindsight-personal` | sa | DevOps | activo | Identidad de solo lectura de synapse-adapter-brain-summary (ns synapse) ante AgentGateway: brain.summarize del tenant family lee el banco `personal` por /hindsight-personal (ruta MCP fija de synapse_shared.hindsight_reader, synapse#337), veredicto SC-5237 que levanta la contención SC-4823/SC-4304. Exactamente agentgateway-read:hindsight-personal y ningún agentgateway-write. Creada por su PostSync (hindsight-reader-clients.yaml), nunca a mano. |
| `service-account-synapse-sre-orchestrator` | sa | DevOps | activo | M2M del orquestador SRE de Synapse; porta synapse-sre-m2m y cto-office-send. |

## Contract block

```json
{
  "realm": "edani",
  "measured": "2026-10-27",
  "principals": [
    {
      "username": "agent-jake@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "sre/IT",
      "source": "INFRA-1741 (hallazgo de security SC-7760): identidad propia del navegador compartido de los agentes, alta por GitOps",
      "purpose": "Identidad del Chrome compartido de los agentes para LEER el panel DGX sin poder escribir mandos: grupo /dashboard-viewers y ningún otro (el hook lo quita de /company-operator si estuviera); sin roles de realm más allá del default. Alta, contraseña y membresía por GitOps (agent-jake-user-job.yaml; contraseña en el ítem 1Password keycloak-next-agent-jake, lo escribe security).",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "correo@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "SC-1958/SC-1959 (06-10): alta de la cuenta `correo` «E-dani Correo» en la org Claude Team E-dani; el SSO de claude.ai de la org va por Keycloak (claude-ai-sso), así que su login vive en este realm",
      "purpose": "Cuenta de correo de la org Claude Team E-dani («E-dani Correo»); su login a claude.ai pasa por el SSO de este realm. Sin roles propios.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "daniel.ibanez@alphalinkcrossfit.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "k8s-agentgateway-pocharlies backends/workspace/identity-bindings.yaml (buzón propio de Daniel, admitido 23-09); claude-sessions por OWU-27",
      "purpose": "Cuenta Google de Dani (Alphalink). SSO del realm y usuario de las sesiones de Claude nacidas del chat (OWU-27).",
      "realm_roles": [
        "claude-sessions",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "daniel.ibanez@cloudblue.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "ninguna: solo el propio realm (IdP google, nombre Daniel Ibanez Fernandez)",
      "purpose": "Cuenta Google de trabajo de Dani (CloudBlue); SSO del realm, sin roles propios.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo",
      "flags": [
        "origen-desconocido"
      ]
    },
    {
      "username": "dom.greco@alphalinkcrossfit.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "ninguna: alta en el realm el 2026-10-16 12:36 UTC por la API de admin (auto-registro apagado), sin atributos y sin referencia en ningún repo; adoptada por SC-2522",
      "purpose": "Usuario de origen desconocido; sin roles propios más allá del compuesto del realm.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo",
      "flags": [
        "origen-desconocido"
      ]
    },
    {
      "username": "info@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "k8s-agentgateway-pocharlies backends/workspace/identity-bindings.yaml (GWS_DEFAULT_USER, cuenta del operador)",
      "purpose": "Buzón del negocio (Skirmshop Spain); SSO del realm, grupos edani-operators y skirmbooks-users.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "lays84.mv@gmail.com",
      "type": "humano",
      "client": null,
      "owner": "Leila",
      "source": "k8s-agentgateway-pocharlies backends/workspace/identity-bindings.yaml (usuario de Leila, sub medido 21-09)",
      "purpose": "Cuenta Google de Leila; SSO del realm (grupo edani-users) y su buzón en /workspace; lectura de /social concedida el 30-10 como prerrequisito C4 de P1 de SC-705/SC-1144 (SC-3805); lectura de la memoria personal de Hindsight (agentgateway-read:hindsight-personal, rutas /hindsight-personal y /chat-hindsight-personal) por la decisión de Dani de 03-11-2026, concedida por el PostSync agentgateway-hindsight-personal-grants-job (SC-4304 S6).",
      "realm_roles": [
        "agentgateway-read:hindsight-leila",
        "agentgateway-read:hindsight-personal",
        "agentgateway-read:social",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "me@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "SC-320 (alias SC-100), criterio 6 de SC-44: el usuario main; identity-bindings.yaml (usuario humano de Daniel); agentgateway-write por OWU-80 (veredicto de security de OWU-28, condición (b))",
      "purpose": "Usuario principal del operador; admin del realm por grupos, cto-office-send para /cto-office, el write global agentgateway-write concedido por OWU-80, lectura de /social concedida el 30-10 como prerrequisito C4 de P1 de SC-705/SC-1144 (SC-3805), photos-confirm-delete, el rol humano del gate de borrado del gestor de fotos (INFRA-402 G1; lo concede el PostSync photos-confirm-delete-grant-daniel-job), lectura de la memoria personal de Hindsight (agentgateway-read:hindsight-personal, rutas /hindsight-personal y /chat-hindsight-personal) por la decisión de Dani de 03-11-2026, concedida por el PostSync agentgateway-hindsight-personal-grants-job (SC-4304 S6), y agentgateway-read:photos, la lectura de /photos que trae el token de su app nativa photos-ios (INFRA-1180; lo concede el PostSync photos-app-client-job junto al client público photos-app). Además agentgateway-write:chat-navegador, la ruta /chat-playwright (DGX-2616; PostSync agentgateway-chat-navegador-grants-job).",
      "realm_roles": [
        "agentgateway-muse",
        "agentgateway-read:hindsight-personal",
        "agentgateway-read:photos",
        "agentgateway-read:social",
        "agentgateway-write",
        "agentgateway-write:chat-navegador",
        "cto-office-send",
        "default-roles-edani",
        "photos-confirm-delete"
      ],
      "status": "activo"
    },
    {
      "username": "pocharlies@gmail.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "k8s-agentgateway-pocharlies backends/workspace/identity-bindings.yaml (cuenta Google del operador)",
      "purpose": "Cuenta Google de administración de la plataforma (Plataforma Admin); grupos edani-admins y company-operator.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "qa-con-rol@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "SC-479 / SC-359 (alias SC-665): usuario de prueba con company-operator creado por devops; INFRA-250 (P4 de INFRA-219) lo usa para la prueba de drift",
      "purpose": "Usuario de prueba autenticado CON el grupo company-operator; fixture de la prueba de drift de C5 (INFRA-219). Además está en /edani-operators, que no concede su Job: se mantiene para la QA de producción (DGX-2622).",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "qa-sin-rol@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "SC-479 / SC-359 (alias SC-665): usuario de prueba sin company-operator creado por devops",
      "purpose": "Usuario de prueba autenticado SIN company-operator, para el 403 del backend de company.e-dani.com.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "retirada-propuesta",
      "retirement_reason": "Fixture de SC-479 / SC-665 (Done). Ningún criterio de INFRA-219 ni otra épica abierta lo usa (la prueba de drift de C5 usa qa-con-rol). Decisión del CTO; mientras no se decida sigue activo en el realm."
    },
    {
      "username": "qa-write-sin-vinculo@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "OWU-28 / historia g (fixture C2 reverso; plan del architect nota-architect-plan.md)",
      "purpose": "Fixture C2 reverso de OWU-28 (write sin vínculo Atlassian): usuario de prueba con agentgateway-write, sin grupos ni entrada en atlassian-identity-bindings; login scriptado PKCE por /chat-atlassian con el cliente público agentgateway-chat-mcp. Alta, contraseña y retirada por GitOps (agentgateway-write-fixture-user.sh).",
      "realm_roles": [
        "agentgateway-write",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "qa-owu95@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "OWU-116 (S1 de OWU-95; spec adjunto id 30611, plan del architect nota-architect-plan.md id 30602, cota de security OWU-115 id 30461)",
      "purpose": "Fixture de la ruta bearer de la app nativa openwebui-ios (chat.e-dani.com): usuaria con la que se mide 1.1/1.2/1.3 y de la que qa acuña la API key del guardrail s1-bearer-check.sh (secret de Actions OWU95_TEST_API_KEY). Grupo /edani-users, sin más roles directos que el de abajo; entra una vez por la web antes de probar (el exchange de OWUI no auto-registra). Alta, re-aplicación de contraseña y retirada por GitOps (openwebui-ios-client.sh; contraseña en el ítem 1Password keycloak-next-qa-owu95, lo escribe security). Además agentgateway-write:chat-navegador, la ruta /chat-playwright (DGX-2616; PostSync agentgateway-chat-navegador-grants-job).",
      "realm_roles": [
        "agentgateway-write:chat-navegador",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "qa-sso-test",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "INFRA-561 (usuario de prueba del realm edani para QA, con TOTP en 1Password, alta 05-10); su acceso por sso-chain verificado en INFRA-599 (cierre de la exposición INFRA-556); agentgateway-read:photos declarado por INFRA-1522 (Request de la sesión tech-lead de INFRA-379) y concedido por el PostSync photos-read-grant-qa-job (wave 25), sujeto fijado por id 469f01d4-dba3-47e9-857c-13e01be14522",
      "purpose": "Usuario de prueba de QA para cadenas SSO con TOTP; grupo edani-operators; segundo usuario humano de la app nativa photos-ios (INFRA-1522): su token por el client público photos-app trae la lectura de /photos; sin photos-confirm-delete (el gate de borrado sigue solo en Dani, G1 del architect).",
      "realm_roles": [
        "default-roles-edani",
        "agentgateway-read:photos"
      ],
      "status": "activo"
    },
    {
      "username": "qa-admin@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "SC-7504 (DGX-1950): fixture de la guarda ESCRITURA_CLUSTER (borde + /edani-admins), alta por GitOps",
      "purpose": "Usuario de prueba autenticado CON el grupo /edani-admins, para validar en produccion que las rutas de escritura del panel (POST /api/cron/run, /api/connectors/restart/{name}) devuelven 200 a un miembro del grupo (hoy qa-con-rol recibe 403). Alta, contrasena y membresia por GitOps (qa-admin-fixture-user-job.yaml).",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "qa@e-dani.com",
      "type": "humano",
      "client": null,
      "owner": "QA",
      "source": "SKIRM-494 (Request de la sesión en vivo de SKIRM-484, criterio 3: corregir una factura recibida desde la ficha por la web)",
      "purpose": "Fixture de QA para la web de Skirmbooks (skirmbooks.e-dani.com): única cuenta de prueba en /skirmbooks-users, el grupo que deja pasar oauth2-proxy-skirmbooks; sin roles directos. Ya nominal en gestoria_identity (skirmbooks-gestoria-src migración 0096, aplicada: tenant skirmshop rol owner), así que el login SSO pasa requireTenantRole. Alta, re-aplicación de contraseña y retirada por GitOps (skirmbooks-qa-fixture-user.sh; contraseña en el ítem 1Password keycloak-next-qa, lo escribe security).",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "staticduo@gmail.com",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "INFRA-383 M1B (Browser Harness): la propuesta de identidad Keycloak de Jordi Ibáñez (staticduo, relay 2039) aceptada el 03-10 sustituye los tokens compartidos por principals; alta el 05-10",
      "purpose": "Jordi Ibáñez Fernández (staticduo), colaborador externo de las épicas Browser Harness (INFRA-383/INFRA-413): su principal para gobernar por Keycloak sus propios browsers en sus hosts. Sin roles en este realm.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "uriel",
      "type": "humano",
      "client": null,
      "owner": "Dani (operador)",
      "source": "~/k8s/uriel-proposal/README.md (directorio del workspace, sin repo): client uriel-proposal, solo entra info@urielproductions.com",
      "purpose": "Cuenta del cliente externo Uriel Productions (info@urielproductions.com) para la propuesta viva uriel.e-dani.com.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-agentgateway-mac-cb",
      "type": "sa",
      "client": "agentgateway-mac-cb",
      "owner": "Dani (operador)",
      "source": "ningún ticket ni repo: client creado a mano en el realm (el Mac CloudBlue del paseo SC-2473); declarada por security al cerrar la matriz hindsight (INFRA-974)",
      "purpose": "client_credentials del Mac CloudBlue para la ruta /hindsight-cloudblue de AgentGateway (banco CloudBlue, solo lectura; contenido que solo puede ir a modelos Anthropic/local, nunca a OpenAI/Alibaba).",
      "realm_roles": [
        "agentgateway-read:hindsight-cloudblue",
        "default-roles-edani"
      ],
      "status": "activo",
      "flags": [
        "origen-desconocido"
      ]
    },
    {
      "username": "service-account-agentgateway-mcp",
      "type": "sa",
      "client": "agentgateway-mcp",
      "owner": "DevOps",
      "source": "platform/keycloak-next: agentgateway-read-grants.sh (INFRA-44; SC-6113 para hindsight-personal), agentgateway-hindsight-personal-grants.sh (SC-6113: titular revisado), agentgateway-write-role.sh (SC-44), agentgateway-mcp-token-ttl.sh (INFRA-187)",
      "purpose": "Plano MCP de AgentGateway: las 28 lecturas agentgateway-read:* de la matriz (SC-4051: + hindsight-claude-personal; SC-4304: + hindsight-codigo, corpus del código de los repos del registro ya filtrado por gitleaks; INFRA-402: + photos; SC-5492: − brain, brain-mcp retirado; SC-5827: − offers, offers-mcp retirado; SC-6964: + hindsight-arquitectura, banco de arquitectura de todos los proyectos), agentgateway-write (la escritura del planificador va con el write pelado; SC-2726) y agentgateway-write:nova (INFRA-1224: la ruta /nova exige el rol literal, el write global no la pasa; es el JWT con el que las sesiones de Claude de Dani llaman a Nova). Además agentgateway-read:hindsight-personal, fuera de la matriz (SC-6113, decisión de Dani, dueño del banco, 20-11-2026: «el personal quiero que se pueda consultar»; todas las sesiones de Claude, que llaman con este JWT por el auth-proxy 127.0.0.1:8790 de paseo-0 y company-0, consultan claude-personal y personal; deja sin efecto para este SA la regla de SC-4051 «los bancos personales no viajan en el SA compartido»). Riesgo: el SA lo comparten todas las sesiones del auth-proxy, también las que el router manda a proveedores fuera del clúster (la misma exposición que ya tiene claude-personal).",
      "realm_roles": [
        "agentgateway-read:alphalink",
        "agentgateway-read:analytics",
        "agentgateway-read:atlassian",
        "agentgateway-read:dgx-control",
        "agentgateway-read:gsc",
        "agentgateway-read:hindsight-arquitectura",
        "agentgateway-read:hindsight-claude-personal",
        "agentgateway-read:hindsight-codigo",
        "agentgateway-read:hindsight-personal",
        "agentgateway-read:hindsight-shopify-contenido",
        "agentgateway-read:hindsight-tienda",
        "agentgateway-read:image",
        "agentgateway-read:merchant",
        "agentgateway-read:photos",
        "agentgateway-read:picqer",
        "agentgateway-read:plaud",
        "agentgateway-read:shopify",
        "agentgateway-read:shopify-admin",
        "agentgateway-read:skills",
        "agentgateway-read:skirmshop-plugins",
        "agentgateway-read:social",
        "agentgateway-read:stt",
        "agentgateway-read:studio",
        "agentgateway-read:synapse",
        "agentgateway-read:synapse-sre",
        "agentgateway-read:synapse-tools",
        "agentgateway-read:tts",
        "agentgateway-read:weight",
        "agentgateway-read:workspace",
        "agentgateway-write",
        "agentgateway-write:nova",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-analisis",
      "type": "sa",
      "client": "analisis",
      "owner": "Analisis (plataforma SC-2951/SC-2956)",
      "source": "creado por security por admin API en SC-2967 ([SEC] de la etapa 0 de SC-2951; el rol agentgateway-write:compania-propuestas con el veredicto de SC-2963) sin declaracion en GitOps; adoptado por SC-1282 (keycloak-role-drift), medido en el realm vivo 2026-10-27",
      "purpose": "Identidad M2M de la plataforma de analisis (los seis revisores de SC-2956): propone por /compania (agentgateway-write:compania-propuestas, nunca :compania), navega por /playwright (agentgateway-write:analisis, seis tools) y lee /atlassian, /social y /synapse.",
      "realm_roles": [
        "agentgateway-read:atlassian",
        "agentgateway-read:social",
        "agentgateway-read:synapse",
        "agentgateway-write:analisis",
        "agentgateway-write:compania-propuestas",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-atlassian-mcp-probe",
      "type": "sa",
      "client": "atlassian-mcp-probe",
      "owner": "DevOps",
      "source": "SC-1834 (H4 de SC-1728): sonda de salud del plano Atlassian (Deployment atlassian-mcp-probe, ns monitoring, k8s-observability-pocharlies); el binding de su sub a la cuenta `sonda` está en k8s-agentgateway-pocharlies backends/atlassian-mcp/atlassian-identity-bindings.yaml y el contrato en su CONTRACTS.yaml",
      "purpose": "Sonda de round-trip MCP del plano Atlassian: llama a la ruta /atlassian-probe (única herramienta jira_get_issue) con agentgateway-read:atlassian.",
      "realm_roles": [
        "agentgateway-read:atlassian",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-chat-agentgateway",
      "type": "sa",
      "client": "chat-agentgateway",
      "owner": "DevOps",
      "source": "platform/keycloak-next/chat-agentgateway-client.yaml (SC-490; contrato v2 de dominios, PR #142; SC-699 anade la puerta de ruta read:studio)",
      "purpose": "Identidad del chat (/studio) ante AgentGateway: los seis agentgateway-write:<dominio> de su superficie mas agentgateway-read:studio, el rol de ruta que /studio exige desde INFRA-143. SC-4304 S6 (03-11-2026): pierde el grant de agentgateway-read:hindsight-personal que SC-4051 le dio y su scope mapping manual en el client chat-agentgateway — el sidecar del pod chat reenvía CUALQUIER ruta al gateway con el token de este SA (medido 03-11: única conexión real por el sidecar es /studio, cero consumidores del grant), y la memoria personal queda reservada a los dos humanos de la decisión de Dani de 03-11, que la leen por su propio token OAuth con el client dedicado agentgateway-chat-hindsight-mcp.",
      "realm_roles": [
        "agentgateway-read:studio",
        "agentgateway-write:gsc",
        "agentgateway-write:hermes",
        "agentgateway-write:media",
        "agentgateway-write:social",
        "agentgateway-write:synapse",
        "agentgateway-write:workspace",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-claude-sessions-norol",
      "type": "sa",
      "client": "claude-sessions-norol",
      "owner": "QA",
      "source": "OWU-27 (fixture sec-norol de la matriz de qa), creado por admin API fuera de este repo",
      "purpose": "Client de prueba SIN el rol claude-sessions: el 403 de /claude-sessions.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "retirada-propuesta",
      "retirement_reason": "Fixture de la verificación en vivo de OWU-27 (Done 24-09). Ningún manifiesto ni reconciliador lo referencia (grep de k8s-agentgateway-pocharlies, dgx-infra y x86-host-runtime-pocharlies: 0 resultados, 24-09); su secreto solo lo usaron los encargos de qa de OWU-27. Retirarlo exige quitarlo también de los grantees de ROLES.yaml en la misma PR. Decisión del CTO."
    },
    {
      "username": "service-account-claude-sessions-other",
      "type": "sa",
      "client": "claude-sessions-other",
      "owner": "QA",
      "source": "OWU-27 (descripción del client: segundo usuario de prueba, 403 de propiedad), creado por admin API fuera de este repo",
      "purpose": "Segundo sub con claude-sessions: el 403 de propiedad entre sesiones de otro usuario.",
      "realm_roles": [
        "claude-sessions",
        "default-roles-edani"
      ],
      "status": "retirada-propuesta",
      "retirement_reason": "Fixture de la verificación en vivo de OWU-27 (Done 24-09). Ningún manifiesto ni reconciliador lo referencia (grep de k8s-agentgateway-pocharlies, dgx-infra y x86-host-runtime-pocharlies: 0 resultados, 24-09); su secreto solo lo usaron los encargos de qa de OWU-27. Retirarlo exige quitarlo también de los grantees de ROLES.yaml en la misma PR. Decisión del CTO."
    },
    {
      "username": "service-account-claude-sessions-test",
      "type": "sa",
      "client": "claude-sessions-test",
      "owner": "QA",
      "source": "OWU-27 (fixture sec-test de la matriz de qa), creado por admin API fuera de este repo",
      "purpose": "Client de prueba con claude-sessions y agentgateway-read/write:claude-sessions: el camino feliz de /claude-sessions.",
      "realm_roles": [
        "agentgateway-read:claude-sessions",
        "agentgateway-write:claude-sessions",
        "claude-sessions",
        "default-roles-edani"
      ],
      "status": "retirada-propuesta",
      "retirement_reason": "Fixture de la verificación en vivo de OWU-27 (Done 24-09). Ningún manifiesto ni reconciliador lo referencia (grep de k8s-agentgateway-pocharlies, dgx-infra y x86-host-runtime-pocharlies: 0 resultados, 24-09); su secreto solo lo usaron los encargos de qa de OWU-27. Retirarlo exige quitarlo también de los grantees de ROLES.yaml en la misma PR. Decisión del CTO."
    },
    {
      "username": "service-account-cloudblue",
      "type": "sa",
      "client": "cloudblue",
      "owner": "Dani (operador)",
      "source": "ningún ticket ni repo: solo la descripción del client en el realm (CloudBlue -> LiteLLM, scope litellm-cloudblue)",
      "purpose": "client_credentials con el que CloudBlue llama a litellm.e-dani.com (team_id=cloudblue, aud=litellm).",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo",
      "flags": [
        "origen-desconocido"
      ]
    },
    {
      "username": "service-account-company-metrics-agentgateway",
      "type": "sa",
      "client": "company-metrics-agentgateway",
      "owner": "DevOps",
      "source": "SC-255 (épica SC-226): Company metrics MCP consumer, creado por admin API",
      "purpose": "Consumidor MCP de las métricas de la compañía; porta company-metrics-read.",
      "realm_roles": [
        "company-metrics-read",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-correo-agente-lectura",
      "type": "sa",
      "client": "correo-agente-lectura",
      "owner": "DevOps",
      "source": "DGX-1218 (PR-2 de la épica DGX-1209, agente de casos de Postia); condición 3 de security de DGX-1209 (comentarios 37045 y 37075); k8s-agentgateway-pocharlies#221 (reglas del gateway); creado por platform/keycloak-next/correo-agente-clients.yaml, nunca a mano; el secreto lo copia devops a 1Password tras el sync (RUNBOOK sección 19); el binding por sub a los buzones del núcleo en k8s-agentgateway-pocharlies backends/workspace/identity-bindings.yaml va en el mismo cambio de GitOps que el buzón",
      "purpose": "Identidad de lectura del agente de casos de Postia ante AgentGateway: los agentgateway-read:<ruta> de sus perfiles (picqer, shopify, shopify-admin, skirmshop-plugins, workspace) y ningún agentgateway-write*.",
      "realm_roles": [
        "agentgateway-read:picqer",
        "agentgateway-read:shopify",
        "agentgateway-read:shopify-admin",
        "agentgateway-read:skirmshop-plugins",
        "agentgateway-read:workspace",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-correo-ejecutor",
      "type": "sa",
      "client": "correo-ejecutor",
      "owner": "DevOps",
      "source": "DGX-1218 (PR-2 de la épica DGX-1209, agente de casos de Postia); condición 3 de security de DGX-1209 (comentarios 37045 y 37075); k8s-agentgateway-pocharlies#221 (reglas del gateway); creado por platform/keycloak-next/correo-agente-clients.yaml, nunca a mano; el secreto lo copia devops a 1Password tras el sync (RUNBOOK sección 19)",
      "purpose": "Ejecutor de las acciones aprobadas de los casos de Postia: agentgateway-write:correo-ejecutor (order_shipping_line_replace, order_returnable_lines_get, return_create, labels_pickup_create) y agentgateway-read:shopify-admin para pasar la puerta de la ruta. Nunca el agentgateway-write pelado ni otro dominio.",
      "realm_roles": [
        "agentgateway-read:shopify-admin",
        "agentgateway-write:correo-ejecutor",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-jarvis-echo",
      "type": "sa",
      "client": "jarvis-echo",
      "owner": "DevOps",
      "source": "INFRA-411 (skill jarvis-alexa; client creado a mano el 03-10 por la API de admin — cauce corregido en INFRA-477); veredicto de security en k8s-agentgateway-pocharlies#170 (identity-bindings del sub 1bcb6c47-0a01-4717-959d-9755e2c9ad36); adoptado por platform/keycloak-next/jarvis-echo-client.yaml",
      "purpose": "Identidad M2M de la skill de Alexa jarvis-alexa (ns jarvis): lee el calendario de la Agenda del Echo Show con calendar_list_events por AgentGateway /workspace. Solo lectura: agentgateway-read:workspace; nunca agentgateway-write.",
      "realm_roles": [
        "agentgateway-read:workspace",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-keycloak-rbac-auditor",
      "type": "sa",
      "client": "keycloak-rbac-auditor",
      "owner": "DevOps",
      "source": "INFRA-250 (P4 de INFRA-219): platform/keycloak-next/keycloak-rbac-auditor-client.yaml, identidad del CronJob keycloak-role-drift",
      "purpose": "Auditor de solo lectura del realm para el CronJob keycloak-role-drift (view-realm, view-users, query-users, query-groups de realm-management; sin view-clients ni manage-*).",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-openclaw-readonly-agentgateway",
      "type": "sa",
      "client": "openclaw-readonly-agentgateway",
      "owner": "DevOps",
      "source": "platform/keycloak-next/openclaw-readonly-clients.yaml (618ddea, 10-07); cto-office-send por SC-320 / SC-44",
      "purpose": "Identidad de solo lectura de OpenClaw ante AgentGateway, más cto-office-send.",
      "realm_roles": [
        "agentgateway-read:gsc",
        "agentgateway-read:plaud",
        "agentgateway-read:skirmshop-plugins",
        "agentgateway-read:studio",
        "agentgateway-read:synapse",
        "agentgateway-read:synapse-tools",
        "cto-office-send",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-openwebui-ios-owui",
      "type": "sa",
      "client": "openwebui-ios-owui",
      "owner": "DevOps",
      "source": "OWU-116 (S1 de OWU-95); cota de security OWU-115 (nota id 30461); creado por platform/keycloak-next/openwebui-ios-client.yaml, nunca a mano; el secreto en 1Password `keycloak-next-openwebui-ios-owui` (campo client_secret, lo escribe security) vía ExternalSecret openwebui-ios-owui-client (ns keycloak) y su gemelo en dgx-infra (k8s/apps/chat/externalsecret-oauth.yaml → Secret chat-oauth-client, ns chat)",
      "purpose": "SA derivada del cliente confidencial `openwebui-ios-owui`: la identidad con la que Open WebUI (ns chat) se autentica ante Keycloak para validar el token del usuario (userinfo/introspección) en el token exchange nativo que usa la app openwebui-ios. Sin roles de realm: no consume AgentGateway ni ninguna ruta.",
      "realm_roles": [
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-synapse-draft-orchestrator",
      "type": "sa",
      "client": "synapse-draft-orchestrator",
      "owner": "DevOps",
      "source": "platform/keycloak-next/synapse-sre-client.yaml (1c3babc, 14-07: identidad M2M de borradores de Synapse)",
      "purpose": "M2M de los borradores de Synapse; porta synapse-draft-m2m.",
      "realm_roles": [
        "default-roles-edani",
        "synapse-draft-m2m"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-synapse-sre-orchestrator",
      "type": "sa",
      "client": "synapse-sre-orchestrator",
      "owner": "DevOps",
      "source": "platform/keycloak-next/synapse-sre-client.yaml (#46/#47, 14-07); SC-320 (alias SC-100), criterio 6 de SC-44: la SA del agente de operaciones",
      "purpose": "M2M del orquestador SRE de Synapse; porta synapse-sre-m2m y cto-office-send.",
      "realm_roles": [
        "cto-office-send",
        "default-roles-edani",
        "synapse-sre-m2m"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-socialmedia-hindsight",
      "type": "sa",
      "client": "socialmedia-hindsight",
      "owner": "DevOps",
      "source": "SC-4304 S6 (veredicto de security 02-11); platform/keycloak-next/hindsight-reader-clients.yaml",
      "purpose": "Identidad M2M del mcp-server de whatsappmcp (ns whatsapp-mcp): búsqueda semántica de mensajes sobre el banco `personal` de Hindsight (la memoria de conversaciones que el propio servicio retiene) por AgentGateway /hindsight-personal. Solo lectura: agentgateway-read:hindsight-personal.",
      "realm_roles": [
        "agentgateway-read:hindsight-personal",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-agentgateway-smoke-operator",
      "type": "sa",
      "client": "agentgateway-smoke-operator",
      "owner": "DevOps",
      "source": "INFRA-1189 (Request de la sesión tech-lead de INFRA-218, 05-11-2026); fixture del smoke de la frontera de escritura scripts/smoke-write-role.sh (C7 de la épica INFRA-218); creado por platform/keycloak-next/agentgateway-smoke-operator-client.yaml, nunca a mano; el secreto lo leen sus consumidores por la admin API (clients/<uuid>/client-secret), sin item de 1Password: solo dos lecturas revisadas",
      "purpose": "El OPERATOR_TOKEN del smoke: principal que pasa las puertas de ruta de /social y /workspace (agentgateway-read:social y agentgateway-read:workspace) y NO tiene ningún agentgateway-write*, que es justo la ausencia que el smoke prueba (la herramienta de moderación ausente de su tools/list y su tools/call denegado).",
      "realm_roles": [
        "agentgateway-read:social",
        "agentgateway-read:workspace",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-nova-hindsight-tienda",
      "type": "sa",
      "client": "nova-hindsight-tienda",
      "owner": "DevOps",
      "source": "INFRA-1245 (veredicto de security INFRA-1248, 10-11-2026); platform/keycloak-next/hindsight-reader-clients.yaml; condición vinculante C1 del veredicto: con banco cargado ningún modelo fuera del clúster corre el turno (k8s-nova-pocharlies#40)",
      "purpose": "Identidad M2M de solo lectura de Nova (el agente de voz, ns nova): búsqueda semántica sobre el banco `tienda` de Hindsight por AgentGateway /hindsight-tienda, en sus propias llamadas. Solo lectura: agentgateway-read:hindsight-tienda, ningún agentgateway-write (C2). El veredicto INFRA-1248 admite el banco con PII de clientes porque el TTS/STT de Nova son locales (sin pata Amazon) y C1 mantiene el contenido dentro del clúster; la denegación del 05-11 sigue en pie para jarvis/Alexa.",
      "realm_roles": [
        "agentgateway-read:hindsight-tienda",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-nova-hindsight-claude-personal",
      "type": "sa",
      "client": "nova-hindsight-claude-personal",
      "owner": "DevOps",
      "source": "INFRA-1245 (veredicto de security INFRA-1248, 10-11-2026); platform/keycloak-next/hindsight-reader-clients.yaml; condición vinculante C1 del veredicto: con banco cargado ningún modelo fuera del clúster corre el turno (k8s-nova-pocharlies#40)",
      "purpose": "Identidad M2M de solo lectura de Nova (el agente de voz, ns nova): búsqueda semántica sobre el banco `claude-personal` de Hindsight por AgentGateway /hindsight-claude-personal (mismo vector de salida que tienda, misma condición C1). Solo lectura: agentgateway-read:hindsight-claude-personal, ningún agentgateway-write (C2).",
      "realm_roles": [
        "agentgateway-read:hindsight-claude-personal",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-nova-hindsight-personal",
      "type": "sa",
      "client": "nova-hindsight-personal",
      "owner": "DevOps",
      "source": "INFRA-1245 (veredicto de security INFRA-1248, 10-11-2026); platform/keycloak-next/hindsight-reader-clients.yaml; condición vinculante C1 del veredicto: con banco cargado ningún modelo fuera del clúster corre el turno (k8s-nova-pocharlies#40)",
      "purpose": "Identidad M2M de solo lectura de Nova (el agente de voz, ns nova): banco `personal` de Hindsight por AgentGateway /hindsight-personal, en sus propias llamadas (el perfil personal existe para las llamadas de Dani, decisión 09/10-11; la decisión del 03-11 acota los lectores humanos, no las identidades de servicio dedicadas — precedente secretarias y socialmedia-hindsight). Solo lectura: agentgateway-read:hindsight-personal, ningún agentgateway-write (C2); titular revisado del PostSync agentgateway-hindsight-personal-grants (wave 25).",
      "realm_roles": [
        "agentgateway-read:hindsight-personal",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-orca-secretaria-agentgateway",
      "type": "sa",
      "client": "orca-secretaria-agentgateway",
      "owner": "DevOps",
      "source": "INFRA-2037 (veredicto de security, 26-12-2026); platform/keycloak-next/hindsight-reader-clients.yaml",
      "purpose": "Identidad M2M de solo lectura de la mesa secretaria: bancos `secretaria` y `alpha` de Hindsight por AgentGateway. La usa un auth-proxy propio en su pod; otro proceso del mismo pod puede llamar a ese puerto.",
      "realm_roles": [
        "agentgateway-read:hindsight-alpha",
        "agentgateway-read:hindsight-secretaria",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-nova-hindsight-cloudblue",
      "type": "sa",
      "client": "nova-hindsight-cloudblue",
      "owner": "DevOps",
      "source": "INFRA-1245 (veredicto de security INFRA-1248, 10-11-2026); platform/keycloak-next/hindsight-reader-clients.yaml; condición vinculante C1 del veredicto: con banco cargado ningún modelo fuera del clúster corre el turno (k8s-nova-pocharlies#40)",
      "purpose": "Identidad M2M de solo lectura de Nova (el agente de voz, ns nova): banco `cloudblue` de Hindsight por AgentGateway /hindsight-cloudblue. Solo lectura: agentgateway-read:hindsight-cloudblue, ningún agentgateway-write (C2); C1 satisface la restricción de proveedor declarada del rol (contenido CloudBlue solo a identidades Anthropic/local). El grant lo posee su propio Job wave 24: el rol no tiene reconciliador de titulares (INFRA-974 lo dejó fuera de la matriz a propósito; precedente service-account-agentgateway-mac-cb).",
      "realm_roles": [
        "agentgateway-read:hindsight-cloudblue",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-nova-atlassian",
      "type": "sa",
      "client": "nova-atlassian",
      "owner": "DevOps",
      "source": "INFRA-1245 (veredicto de security INFRA-1248, 10-11-2026) + INFRA-1382/INFRA-1493 (veredicto INFRA-1396 de 15-11 enmendado por INFRA-1493 de 20-11, que concede el rol acotado de escritura); platform/keycloak-next/hindsight-reader-clients.yaml; el identity-binding del sub en el gateway está en el tronco (accounts: [nova], default: nova)",
      "purpose": "Identidad M2M de Nova (el agente de voz, ns nova) ante AgentGateway /atlassian: lecturas de Jira/Confluence (jira_get_issue, jira_search, confluence_search, confluence_get_page) y, desde INFRA-1493, las tres escrituras de Jira (jira_add_comment, jira_edit_comment, jira_create_issue) atribuidas a la cuenta jira-agent-nova por el binding del sub. Exactamente agentgateway-read:atlassian y agentgateway-write:atlassian-nova; nunca el write pelado (condición 3 del veredicto INFRA-1396).",
      "realm_roles": [
        "agentgateway-read:atlassian",
        "agentgateway-write:atlassian-nova",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-synapse-hindsight-personal",
      "type": "sa",
      "client": "synapse-hindsight-personal",
      "owner": "DevOps",
      "source": "SC-5237 (veredicto de security, 10-11-2026, Request de la sesión it de SC-5224); platform/keycloak-next/hindsight-reader-clients.yaml; contención SC-4823/SC-4304 del manifiesto deployment-adapter-brain-summary.yaml (k8s-synapse-pocharlies@deploy/prod)",
      "purpose": "Identidad M2M de solo lectura de synapse-adapter-brain-summary (ns synapse): brain.summarize del tenant family lee el banco `personal` de Hindsight por la ruta MCP fija /hindsight-personal de synapse_shared.hindsight_reader (synapse#337), levantando la contención fail-closed que SC-4304 dejó puesta hasta autorización expresa de security. El reader es de solo lectura por construcción (URL y client literales, sin clave de tenant, sin plano de escritura). Solo lectura: agentgateway-read:hindsight-personal, ningún agentgateway-write; titular revisado del PostSync agentgateway-hindsight-personal-grants (wave 25). La credencial la copia security a 1Password (item agentgateway-prod, campo synapse_hindsight_personal_client_secret) tras el primer sync; el consumidor la monta con su propio ExternalSecret (PR de k8s-synapse).",
      "realm_roles": [
        "agentgateway-read:hindsight-personal",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-orca-pods-test-agentgateway",
      "type": "sa",
      "client": "orca-pods-test-agentgateway",
      "owner": "DevOps",
      "source": "INFRA-1748 (veredicto de security sobre INFRA-1748, 13-12-2026); creado por platform/keycloak-next/orca-pods-test-agentgateway-client.yaml, nunca a mano; el secreto lo genera Keycloak y security lo copia al item de 1Password orca-pods-test-agentgateway (vault k8s-pocharlies, campo KC_CLIENT_SECRET), que lee el ExternalSecret del chart orca-pods (values-test.yaml)",
      "purpose": "Identidad M2M de la instancia de prueba de orca-pods (ns orca-pods-test): el sidecar auth-proxy de cada pod de workspace acuña con ella el token de las rutas MCP de AgentGateway para las sesiones de Claude, sin compartir el secreto de agentgateway-mcp con producción. Solo lectura: las 28 lecturas de la matriz agentgateway-read-grants y agentgateway-read:hindsight-personal (SC-6113, titular revisado del PostSync agentgateway-hindsight-personal-grants), ningún agentgateway-write.",
      "realm_roles": [
        "agentgateway-read:alphalink",
        "agentgateway-read:analytics",
        "agentgateway-read:atlassian",
        "agentgateway-read:dgx-control",
        "agentgateway-read:gsc",
        "agentgateway-read:hindsight-arquitectura",
        "agentgateway-read:hindsight-claude-personal",
        "agentgateway-read:hindsight-codigo",
        "agentgateway-read:hindsight-personal",
        "agentgateway-read:hindsight-shopify-contenido",
        "agentgateway-read:hindsight-tienda",
        "agentgateway-read:image",
        "agentgateway-read:merchant",
        "agentgateway-read:photos",
        "agentgateway-read:picqer",
        "agentgateway-read:plaud",
        "agentgateway-read:shopify",
        "agentgateway-read:shopify-admin",
        "agentgateway-read:skills",
        "agentgateway-read:skirmshop-plugins",
        "agentgateway-read:social",
        "agentgateway-read:stt",
        "agentgateway-read:studio",
        "agentgateway-read:synapse",
        "agentgateway-read:synapse-sre",
        "agentgateway-read:synapse-tools",
        "agentgateway-read:tts",
        "agentgateway-read:weight",
        "agentgateway-read:workspace",
        "default-roles-edani"
      ],
      "status": "activo"
    },
    {
      "username": "service-account-orca-atlantic-pods-agentgateway",
      "type": "sa",
      "client": "orca-atlantic-pods-agentgateway",
      "owner": "DevOps",
      "source": "INFRA-1776 (veredicto de security sobre INFRA-1776, 16-12-2026, comentario 70703); creado por platform/keycloak-next/orca-atlantic-pods-agentgateway-client.yaml, nunca a mano; el secreto lo genera Keycloak y security lo copia al item de 1Password orca-atlantic-pods-agentgateway (vault k8s-pocharlies, campo KC_CLIENT_SECRET), que lee el ExternalSecret del chart orca-pods en los values de la instancia de producción",
      "purpose": "Identidad M2M de la instancia de producción de orca-pods (ns orca): el sidecar auth-proxy de cada pod de workspace acuña con ella el token de las rutas MCP de AgentGateway para las sesiones de Claude, sin compartir el secreto de agentgateway-mcp. Solo lectura: las 28 lecturas de la matriz agentgateway-read-grants y agentgateway-read:hindsight-personal (SC-6113, titular revisado del PostSync agentgateway-hindsight-personal-grants), ningún agentgateway-write*.",
      "realm_roles": [
        "agentgateway-read:alphalink",
        "agentgateway-read:analytics",
        "agentgateway-read:atlassian",
        "agentgateway-read:dgx-control",
        "agentgateway-read:gsc",
        "agentgateway-read:hindsight-arquitectura",
        "agentgateway-read:hindsight-claude-personal",
        "agentgateway-read:hindsight-codigo",
        "agentgateway-read:hindsight-personal",
        "agentgateway-read:hindsight-shopify-contenido",
        "agentgateway-read:hindsight-tienda",
        "agentgateway-read:image",
        "agentgateway-read:merchant",
        "agentgateway-read:photos",
        "agentgateway-read:picqer",
        "agentgateway-read:plaud",
        "agentgateway-read:shopify",
        "agentgateway-read:shopify-admin",
        "agentgateway-read:skills",
        "agentgateway-read:skirmshop-plugins",
        "agentgateway-read:social",
        "agentgateway-read:stt",
        "agentgateway-read:studio",
        "agentgateway-read:synapse",
        "agentgateway-read:synapse-sre",
        "agentgateway-read:synapse-tools",
        "agentgateway-read:tts",
        "agentgateway-read:weight",
        "agentgateway-read:workspace",
        "default-roles-edani"
      ],
      "status": "activo"
    }
  ]
}
```
