import base64
import json
import os
import pathlib
import subprocess
import tempfile
import textwrap
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "platform" / "keycloak-next"

READ_ROUTES = [
    "alphalink",
    "analytics", "atlassian", "dgx-control", "gsc", "hindsight-arquitectura", "hindsight-claude-personal", "hindsight-codigo", "hindsight-shopify-contenido", "hindsight-tienda",
    "image",
    "merchant", "photos", "picqer", "plaud", "shopify", "shopify-admin",
    "skills", "skirmshop-plugins", "social", "stt", "studio", "synapse", "synapse-sre",
    "synapse-tools", "tts", "weight", "workspace",
]
OPENCLAW_ROUTES = ["gsc", "plaud", "skirmshop-plugins", "studio", "synapse", "synapse-tools"]

READ_ROLE_NAMES = [f"agentgateway-read:{route}" for route in READ_ROUTES]
OPENCLAW_ROLE_NAMES = [f"agentgateway-read:{route}" for route in OPENCLAW_ROUTES]
MCP_SA = "service-account-agentgateway-mcp"
OC_SA = "service-account-openclaw-readonly-agentgateway"
# SC-699 (2026-09-26): the chat service account is a reviewed holder of the
# shared route role agentgateway-read:studio (granted by
# chat-agentgateway-client.sh; this hook only widens the allowlist).
CHAT_SA = "service-account-chat-agentgateway"
CHAT_SHARED_ROLES = ["agentgateway-read:studio"]
# INFRA-477 (2026-10-04): service-account-jarvis-echo is a reviewed holder of
# the shared route role agentgateway-read:workspace (granted by
# jarvis-echo-client.sh; this hook only widens the allowlist).
JARVIS_SA = "service-account-jarvis-echo"
JARVIS_SHARED_ROLES = ["agentgateway-read:workspace"]
# INFRA-676 (2026-10-07): service-account-hermes-enviar is a reviewed holder of
# the same shared route role (granted by hermes-enviar-client.sh; this hook
# only widens the allowlist).
ENVIAR_SA = "service-account-hermes-enviar"
# SC-3805 (2026-10-31): the two human holders of the shared route role
# agentgateway-read:social (Daniel and Leila), granted by admin API in the
# SC-705/SC-1144 P1 prerequisite C4 session; this hook only widens the
# allowlist, it never re-issues a human grant.
HUMANOS_USERNAMES = ["me@e-dani.com", "lays84.mv@gmail.com"]
# INFRA-1245 (2026-11-10, security verdict INFRA-1248): three of the five
# read-only identities of Nova (the voice agent, ns nova) are reviewed holders
# of shared route roles, each of exactly one (granted by
# hindsight-reader-client.sh, wave 24; this hook only widens the allowlist).
NOVA_TIENDA_SA = "service-account-nova-hindsight-tienda"
NOVA_TIENDA_SHARED_ROLES = ["agentgateway-read:hindsight-tienda"]
NOVA_CLAUDE_PERSONAL_SA = "service-account-nova-hindsight-claude-personal"
NOVA_CLAUDE_PERSONAL_SHARED_ROLES = ["agentgateway-read:hindsight-claude-personal"]
NOVA_ATLASSIAN_SA = "service-account-nova-atlassian"
NOVA_ATLASSIAN_SHARED_ROLES = ["agentgateway-read:atlassian"]
# SC-6113 (2026-11-20, decision of Dani): the route role of /hindsight-personal
# rides the shared plane — granted to the shared SA, mapped into its client
# scope and pinned in its exact token by this hook — but it is NOT a matrix
# role: never created, holder-set checked nor deleted here (the catalog and the
# wave-25 agentgateway-hindsight-personal-grants hook own those).
PERSONAL_ROLE = "agentgateway-read:hindsight-personal"

# Measured 2026-09-12 (INFRA-44/INFRA-46): agentgateway-mcp with
# fullScopeAllowed=true carries the reviewed 23 PLUS the flattened composites
# of the service account's default-roles-edani (26 exact; 22/25 before
# INFRA-380). With
# fullScopeAllowed=false the defaults do NOT travel — openclaw-readonly-
# agentgateway measured exactly its reviewed set (7 then, 8 since INFRA-380) —
# so after INFRA-45's flip the
# exact expected agentgateway-mcp set is the reviewed 23.
TOKEN_DEFAULT_ROLES = ["default-roles-edani", "offline_access", "uma_authorization"]
MCP_TOKEN_ON_ROLES = READ_ROLE_NAMES + ["agentgateway-write", "agentgateway-write:nova", PERSONAL_ROLE] + TOKEN_DEFAULT_ROLES
MCP_TOKEN_OFF_ROLES = ["agentgateway-write", "agentgateway-write:nova", PERSONAL_ROLE] + READ_ROLE_NAMES
DEFAULT_OC_ROLES = ["cto-office-send"] + OPENCLAW_ROLE_NAMES


def make_token(roles, azp):
    claims = json.dumps(
        {
            "azp": azp,
            "aud": "mcp.lan.e-dani.com",
            "realm_access": {"roles": roles},
        },
        separators=(",", ":"),
    )
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(claims.encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


FAKE_KCADM = textwrap.dedent(
    """\
    #!/bin/sh
    command="$1"
    shift
    state="$FAKE_STATE"
    journal="$FAKE_JOURNAL"
    printf '%s %s\\n' "$command" "$*" >>"$journal"

    case "$command" in
      config)
        client=""
        config=""
        prev=""
        for a in "$@"; do
          [ "$prev" = "--config" ] && config="$a"
          [ "$prev" = "--client" ] && client="$a"
          prev="$a"
        done
        if [ -n "$client" ]; then
          case "$client" in
            agentgateway-mcp)
              # Model the measured Keycloak behavior (INFRA-46): the realm
              # defaults travel in the token only while fullScopeAllowed is
              # true. The fake serves the ON token when the flag is true
              # (or unset — a fresh realm starts with the flag on) and the
              # OFF token when it is false.
              if [ -f "$state/fullscope-mcp" ] && grep -qx false "$state/fullscope-mcp"; then
                token="$FAKE_TOKEN_MCP_OFF"
              else
                token="$FAKE_TOKEN_MCP_ON"
              fi
              ;;
            openclaw-readonly-agentgateway) token="$FAKE_TOKEN_OC" ;;
            *) exit 61 ;;
          esac
          printf '{"token": "%s"}\\n' "$token" >"$config"
        fi
        exit 0
        ;;
      get)
        endpoint="$1"
        shift
        fields=""
        query=""
        prev=""
        for a in "$@"; do
          [ "$prev" = "--fields" ] && fields="$a"
          case "$a" in clientId=*) query="$a" ;; esac
          prev="$a"
        done
        case "$endpoint" in
          clients)
            case "$query" in
              clientId=agentgateway-mcp) printf 'mcp-uuid\\n' ;;
              clientId=openclaw-readonly-agentgateway) printf 'oc-uuid\\n' ;;
              *) exit 62 ;;
            esac
            ;;
          clients/mcp-uuid|clients/oc-uuid)
            case "$fields" in
              id) printf '%s\\n' "${endpoint#clients/}" ;;
              enabled|serviceAccountsEnabled) printf 'true\\n' ;;
              fullScopeAllowed)
                if [ "$endpoint" = clients/oc-uuid ]; then
                  printf 'false\\n'
                elif [ -f "$state/fullscope-mcp" ]; then
                  cat "$state/fullscope-mcp"
                else
                  printf 'true\\n'
                fi
                ;;
              *) exit 63 ;;
            esac
            ;;
          clients/mcp-uuid/service-account-user)
            case "$fields" in
              id) printf 'mcp-sa\\n' ;;
              username) printf '%s\\n' 'service-account-agentgateway-mcp' ;;
              *) exit 64 ;;
            esac
            ;;
          clients/oc-uuid/service-account-user)
            case "$fields" in
              id) printf 'oc-sa\\n' ;;
              username) printf '%s\\n' 'service-account-openclaw-readonly-agentgateway' ;;
              *) exit 65 ;;
            esac
            ;;
          clients/mcp-uuid/scope-mappings/realm)
            [ -f "$state/scope-mcp" ] && cat "$state/scope-mcp"
            ;;
          clients/oc-uuid/scope-mappings/realm)
            [ -f "$state/scope-oc" ] && cat "$state/scope-oc"
            ;;
          clients/mcp-uuid/client-secret|clients/oc-uuid/client-secret)
            printf 'not-a-real-secret\\n'
            ;;
          roles)
            [ -f "$state/roles" ] && cat "$state/roles"
            ;;
          roles/*/users)
            role="${endpoint#roles/}"
            role="${role%/users}"
            if [ -f "$state/users" ]; then
              sed -n "s#^$role|\\(..*\\)#\\1#p" "$state/users"
            fi
            ;;
          roles/*/groups)
            [ -f "$state/group-violation" ] && printf '/edani-admins\\n'
            ;;
          roles/*)
            role="${endpoint#roles/}"
            if [ "$role" = agentgateway-write ]; then
              # Pre-existing role owned by the write-role reconciler: always
              # resolvable, never created or deleted by this script.
              case "$fields" in
                id) printf 'id-write\\n' ;;
                composite) printf 'false\\n' ;;
              esac
            elif [ "$role" = agentgateway-write:nova ]; then
              # INFRA-1224/INFRA-1234: pre-existing role owned by
              # agentgateway-domain-roles.sh (wave 19): always resolvable,
              # never created or deleted by this script.
              case "$fields" in
                id) printf 'id-nova\\n' ;;
                composite) printf 'false\\n' ;;
              esac
            elif [ "$role" = agentgateway-read:hindsight-personal ]; then
              # SC-6113: pre-existing role owned by the catalog (created by
              # security in SC-4051): resolvable unless the test removed it,
              # never created or deleted by this script.
              [ -f "$state/personal-role-missing" ] && exit 1
              case "$fields" in
                id) printf 'id-personal\\n' ;;
                composite) printf 'false\\n' ;;
              esac
            elif [ -f "$state/roles" ] && grep -Fxq "$role,false" "$state/roles"; then
              case "$fields" in
                id) printf 'id-%s\\n' "$role" ;;
                composite) printf 'false\\n' ;;
              esac
            else
              exit 1
            fi
            ;;
          users/*/role-mappings/realm)
            uid="${endpoint#users/}"
            uid="${uid%/role-mappings/realm}"
            [ -f "$state/grants-$uid" ] && cat "$state/grants-$uid"
            ;;
          *)
            exit 66
            ;;
        esac
        ;;
      create)
        endpoint="$1"
        shift
        body=""
        name=""
        prev=""
        for a in "$@"; do
          [ "$prev" = "-b" ] && body="$a"
          prev="$a"
          case "$a" in name=*) name="$a" ;; esac
        done
        extract_names() {
          printf '%s\\n' "$body" | tr ',' '\\n' | sed -n 's/.*"name":"\\([^"]*\\)".*/\\1/p'
        }
        case "$endpoint" in
          roles)
            printf '%s,false\\n' "${name#name=}" >>"$state/roles"
            ;;
          clients/mcp-uuid/scope-mappings/realm)
            extract_names >>"$state/scope-mcp"
            ;;
          clients/oc-uuid/scope-mappings/realm)
            extract_names >>"$state/scope-oc"
            ;;
          users/mcp-sa/role-mappings/realm)
            extract_names >>"$state/grants-mcp-sa"
            extract_names | sed 's/$/|service-account-agentgateway-mcp/' >>"$state/users"
            ;;
          users/oc-sa/role-mappings/realm)
            extract_names >>"$state/grants-oc-sa"
            extract_names | sed 's/$/|service-account-openclaw-readonly-agentgateway/' >>"$state/users"
            ;;
          *) exit 67 ;;
        esac
        ;;
      update)
        endpoint="$1"
        shift
        for a in "$@"; do
          case "$a" in
            fullScopeAllowed=false) printf 'false\\n' > "$state/fullscope-mcp" ;;
            fullScopeAllowed=true)
              if [ -n "$FAKE_UPDATE_REJECT_RESTORE" ]; then exit 1; fi
              printf 'true\\n' > "$state/fullscope-mcp" ;;
          esac
        done
        ;;
      delete)
        endpoint="$1"
        shift
        case "$endpoint" in
          roles/*)
            # Mimic Keycloak cascade: deleting a realm role removes its
            # members, user grants and client scope mappings.
            role="${endpoint#roles/}"
            for f in grants-mcp-sa grants-oc-sa scope-mcp scope-oc; do
              if [ -f "$state/$f" ]; then
                grep -Fxv "$role" "$state/$f" > "$state/$f.tmp" || true
                mv "$state/$f.tmp" "$state/$f"
              fi
            done
            if [ -f "$state/roles" ]; then
              grep -Fxv "$role,false" "$state/roles" > "$state/roles.tmp" || true
              mv "$state/roles.tmp" "$state/roles"
            fi
            if [ -f "$state/users" ]; then
              sed "\\|^${role}||d" "$state/users" > "$state/users.tmp"
              mv "$state/users.tmp" "$state/users"
            fi
            ;;
          *) exit 69 ;;
        esac
        ;;
      *)
        exit 68
        ;;
    esac
    exit 0
    """
)


def seed_full_state(state):
    (state / "roles").write_text("".join(f"{role},false\n" for role in READ_ROLE_NAMES))
    users = [f"{role}|{MCP_SA}\n" for role in READ_ROLE_NAMES]
    users += [f"{role}|{OC_SA}\n" for role in OPENCLAW_ROLE_NAMES]
    (state / "users").write_text("".join(users))
    # Post-INFRA-45 steady state: the mcp client scope carries
    # agentgateway-write plus the 22 read roles and fullScopeAllowed is false.
    (state / "scope-mcp").write_text(
        "agentgateway-write\nagentgateway-write:nova\n"
        + "".join(f"{role}\n" for role in READ_ROLE_NAMES)
        + f"{PERSONAL_ROLE}\n"
    )
    (state / "scope-oc").write_text(
        "cto-office-send\n" + "".join(f"{role}\n" for role in OPENCLAW_ROLE_NAMES)
    )
    (state / "grants-mcp-sa").write_text(
        "agentgateway-write\nagentgateway-write:nova\n"
        + "".join(f"{role}\n" for role in READ_ROLE_NAMES)
        + f"{PERSONAL_ROLE}\n"
    )
    (state / "grants-oc-sa").write_text(
        "cto-office-send\n" + "".join(f"{role}\n" for role in OPENCLAW_ROLE_NAMES)
    )
    (state / "fullscope-mcp").write_text("false\n")


def seed_full_state_fullscope_on(state):
    seed_full_state(state)
    (state / "fullscope-mcp").write_text("true\n")


class AgentgatewayReadGrantsContractTest(unittest.TestCase):
    def run_reconciler(
        self,
        mode="ensure",
        seed=None,
        expect_ok=True,
        mcp_on_roles=None,
        mcp_off_roles=None,
        oc_roles=None,
        extra_env=None,
    ):
        script = BASE / "scripts" / "agentgateway-read-grants.sh"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            state = tmp_path / "state"
            state.mkdir()
            journal = tmp_path / "journal"
            journal.touch()
            fake_kcadm = tmp_path / "kcadm.sh"
            fake_kcadm.write_text(FAKE_KCADM)
            fake_kcadm.chmod(0o755)
            if seed is not None:
                seed(state)
            env = os.environ.copy()
            env.update(
                {
                    "MODE": mode,
                    "KCADM": str(fake_kcadm),
                    "KC_BOOTSTRAP_ADMIN_USERNAME": "test-admin",
                    "KC_BOOTSTRAP_ADMIN_PASSWORD": "not-a-real-secret",
                    "FAKE_STATE": str(state),
                    "FAKE_JOURNAL": str(journal),
                    "FAKE_TOKEN_MCP_ON": make_token(
                        mcp_on_roles if mcp_on_roles is not None else MCP_TOKEN_ON_ROLES,
                        "agentgateway-mcp",
                    ),
                    "FAKE_TOKEN_MCP_OFF": make_token(
                        mcp_off_roles
                        if mcp_off_roles is not None
                        else MCP_TOKEN_OFF_ROLES,
                        "agentgateway-mcp",
                    ),
                    "FAKE_TOKEN_OC": make_token(
                        oc_roles if oc_roles is not None else DEFAULT_OC_ROLES,
                        "openclaw-readonly-agentgateway",
                    ),
                }
            )
            if extra_env:
                env.update(extra_env)
            result = subprocess.run(
                ["/bin/sh", str(script)],
                capture_output=True,
                text=True,
                env=env,
            )
            state_files = {
                path.name: path.read_text() for path in sorted(state.iterdir())
            }
            if expect_ok:
                self.assertEqual(0, result.returncode, result.stderr)
            return result, journal.read_text(), state_files

    def test_matrix_is_immutable_and_exactly_the_reviewed_routes(self):
        script = (BASE / "scripts" / "agentgateway-read-grants.sh").read_text()
        self.assertEqual(28, len(READ_ROLE_NAMES))  # SC-6964: + hindsight-arquitectura; SC-4304: + hindsight-codigo, + hindsight-shopify-contenido; INFRA-402: + photos; SC-5492: - brain; SC-5827: - offers
        for role in READ_ROLE_NAMES:
            self.assertIn(role, script)
        self.assertIn("READ_ROLE_NAMES is immutable", script)
        # INFRA-1224/INFRA-1234: the literal /nova route role rides the shared plane.
        self.assertIn("NOVA_WRITE_ROLE_NAME is immutable", script)
        self.assertIn("agentgateway-write:nova", script)
        # SC-6113: the /hindsight-personal route role rides the shared plane as
        # its own immutable constant, outside the matrix.
        self.assertIn("PERSONAL_READ_ROLE_NAME is immutable", script)
        self.assertIn('PERSONAL_READ_ROLE_NAME="${PERSONAL_READ_ROLE_NAME:-agentgateway-read:hindsight-personal}"', script)
        self.assertNotIn(PERSONAL_ROLE, READ_ROLE_NAMES)
        expected_reads = script.split('\nEXPECTED_READ_ROLE_NAMES="', 1)[1].split('"', 1)[0]
        self.assertNotIn(PERSONAL_ROLE, expected_reads.split(","))
        self.assertIn("OPENCLAW_READ_ROLE_NAMES is immutable", script)
        # SC-699: the chat holder allowlist is its own reviewed constant.
        self.assertIn("CHAT_READ_ROLE_NAMES is immutable", script)
        self.assertIn("service-account-chat-agentgateway", script)
        # INFRA-477: the jarvis holder allowlist is its own reviewed constant.
        self.assertIn("JARVIS_READ_ROLE_NAMES is immutable", script)
        self.assertIn("service-account-jarvis-echo", script)
        # INFRA-676: so is the hermes-enviar holder allowlist; DGX-1218 adds the
        # two case-agent holders and INFRA-1189 the smoke fixture, and the user
        # listing is bounded by the widest reviewed set (ten, on
        # agentgateway-read:workspace) plus one.
        self.assertIn("ENVIAR_READ_ROLE_NAMES is immutable", script)
        self.assertIn("service-account-hermes-enviar", script)
        # INFRA-1245 (verdict INFRA-1248): the three Nova holder allowlists are
        # their own reviewed constants, one reviewed role per reviewed SA.
        self.assertIn("NOVA_TIENDA_READ_ROLE_NAMES is immutable", script)
        self.assertIn("service-account-nova-hindsight-tienda", script)
        self.assertIn("NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES is immutable", script)
        self.assertIn("service-account-nova-hindsight-claude-personal", script)
        self.assertIn("NOVA_ATLASSIAN_READ_ROLE_NAMES is immutable", script)
        self.assertIn("service-account-nova-atlassian", script)
        self.assertIn('kget "roles/${role}/users" -q first=0 -q max=11', script)
        self.assertNotIn('kget "roles/${role}/users" -q first=0 -q max=9', script)
        self.assertIn("group role-mapping is forbidden (SC-44 C6)", script)
        # INFRA-45: fullScopeAllowed=false is part of the owned matrix.
        self.assertIn("must keep fullScopeAllowed=false", script)
        self.assertIn("fullScopeAllowed=false", script)
        # INFRA-45 v2: the flip is fail-closed with auto-restore — the
        # post-flip mismatch restores the flag (read-back + confirmation
        # mint) before aborting, and a failed restore escalates loudly.
        self.assertIn("before fullScopeAllowed=false", script)
        self.assertIn("restored to true", script)
        self.assertIn("manual intervention required", script)
        self.assertIn("roles/${role}/users", script)
        self.assertIn("roles/${role}/groups", script)
        self.assertIn("mcp.lan.e-dani.com", script)
        # The exact MCP token expectation is the 23 reviewed roles plus the
        # three measured flattened composites (26 total) while the flag is
        # true, and the exact reviewed 23 with the flag off (INFRA-44/45).
        self.assertIn("TOKEN_DEFAULT_ROLE_NAMES", script)
        for role in TOKEN_DEFAULT_ROLES:
            self.assertIn(role, script)
        self.assertNotIn("set -x", script)
        self.assertNotIn('echo "${token}"', script)
        self.assertNotIn('echo "${client_secret}"', script)

    def test_ensure_from_empty_creates_roles_maps_grants_and_verifies_tokens(self):
        result, journal, state_files = self.run_reconciler(mode="ensure", seed=None)
        self.assertIn('"roles":28,"created":28', result.stdout)  # matrix 28 (SC-4304 + INFRA-402 - SC-5492 - SC-5827 + SC-6964)
        self.assertIn('"fullscope_allowed":false', result.stdout)
        self.assertIn('"tokens_verified":true', result.stdout)
        self.assertEqual(28, journal.count("create roles "))
        self.assertEqual(1, journal.count("create clients/mcp-uuid/scope-mappings/realm"))
        self.assertEqual(1, journal.count("create clients/oc-uuid/scope-mappings/realm"))
        self.assertEqual(1, journal.count("create users/mcp-sa/role-mappings/realm"))
        self.assertEqual(1, journal.count("create users/oc-sa/role-mappings/realm"))
        # INFRA-45: the mcp client scope is agentgateway-write plus the 22
        # read roles (23), and the flag ends up false.
        self.assertEqual(31, len(state_files["scope-mcp"].split()))  # write + nova + 28 reads + personal (INFRA-1234, SC-5492, SC-5827, SC-6113, SC-6964)
        self.assertIn(PERSONAL_ROLE, state_files["scope-mcp"].split())
        self.assertIn("agentgateway-write", state_files["scope-mcp"].split())
        self.assertEqual("false\n", state_files["fullscope-mcp"])
        # cto-office-send belongs to the openclaw reconciler: this one maps
        # and grants exactly its seven reviewed roles on that client.
        self.assertEqual(6, len(state_files["scope-oc"].split()))
        self.assertEqual(30, len(state_files["grants-mcp-sa"].split()))  # nova + 28 reads + personal (INFRA-1234, SC-5492, SC-5827, SC-6113, SC-6964)
        self.assertIn(PERSONAL_ROLE, state_files["grants-mcp-sa"].split())
        # SC-6113: the personal role is catalog-owned — granted, never created.
        self.assertNotIn("name=agentgateway-read:hindsight-personal", journal)
        self.assertIn('"grants_agentgateway_mcp":30', result.stdout)
        self.assertEqual(6, len(state_files["grants-oc-sa"].split()))

    def test_ensure_is_no_op_when_full_state_is_present(self):
        result, journal, state_files = self.run_reconciler(
            mode="ensure", seed=seed_full_state
        )
        self.assertIn('"roles":28,"created":0', result.stdout)
        self.assertIn('"fullscope_allowed":false', result.stdout)
        self.assertNotIn("create roles ", journal)
        self.assertNotIn("create clients/", journal)
        self.assertNotIn("create users/", journal)
        # fullScopeAllowed=false is part of the owned matrix: an idempotent
        # run must not even issue the update.
        self.assertNotIn("update ", journal)
        self.assertEqual("false\n", state_files["fullscope-mcp"])

    def test_audit_passes_against_full_state(self):
        result, journal, _ = self.run_reconciler(mode="audit", seed=seed_full_state)
        self.assertIn('"tokens_verified":true', result.stdout)
        self.assertNotIn("create ", journal)

    @staticmethod
    def seed_without_personal(state):
        seed_full_state(state)
        for name in ("scope-mcp", "grants-mcp-sa"):
            lines = (state / name).read_text().splitlines()
            (state / name).write_text("".join(f"{line}\n" for line in lines if line != PERSONAL_ROLE))

    def test_ensure_grants_and_scopes_the_personal_role_without_creating_it(self):
        # SC-6113: the live state before this change (shared SA without the
        # personal grant or scope mapping) converges in one ensure run: one
        # scope mapping and one grant, the role never created, and the final
        # token carries it.
        result, journal, state_files = self.run_reconciler(
            mode="ensure", seed=self.seed_without_personal
        )
        self.assertIn('"tokens_verified":true', result.stdout)
        self.assertEqual(1, journal.count("create clients/mcp-uuid/scope-mappings/realm"))
        self.assertEqual(1, journal.count("create users/mcp-sa/role-mappings/realm"))
        self.assertNotIn("create roles ", journal)
        self.assertIn(PERSONAL_ROLE, state_files["scope-mcp"].split())
        self.assertIn(PERSONAL_ROLE, state_files["grants-mcp-sa"].split())
        # its holder set is the wave-25 hook's business, never inspected here
        self.assertNotIn(f"roles/{PERSONAL_ROLE}/users", journal)

    def test_audit_fails_closed_without_the_personal_grant_or_scope(self):
        result, _, _ = self.run_reconciler(
            mode="audit", seed=self.seed_without_personal, expect_ok=False
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn(f"{PERSONAL_ROLE} is not mapped in the expected set", result.stderr)

    def test_token_without_the_personal_role_fails_closed(self):
        result, _, _ = self.run_reconciler(
            mode="audit", seed=seed_full_state, expect_ok=False,
            mcp_off_roles=[role for role in MCP_TOKEN_OFF_ROLES if role != PERSONAL_ROLE],
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("realm roles are not exactly the reviewed matrix", result.stderr)

    def test_missing_personal_role_fails_closed_and_is_never_created(self):
        def seed(state):
            self.seed_without_personal(state)
            (state / "personal-role-missing").touch()

        result, journal, _ = self.run_reconciler(mode="ensure", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn(f"{PERSONAL_ROLE} is missing from the realm", result.stderr)
        self.assertNotIn("name=agentgateway-read:hindsight-personal", journal)

    def test_personal_role_name_is_immutable(self):
        result, _, _ = self.run_reconciler(
            mode="audit", seed=seed_full_state, expect_ok=False,
            extra_env={"PERSONAL_READ_ROLE_NAME": "agentgateway-read:hindsight-leila"},
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("PERSONAL_READ_ROLE_NAME is immutable", result.stderr)

    def test_group_mapping_fails_closed(self):
        def seed(state):
            seed_full_state(state)
            (state / "group-violation").touch()

        result, _, _ = self.run_reconciler(mode="ensure", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("group role-mapping is forbidden", result.stderr)

    def test_chat_holder_on_the_shared_read_role_passes(self):
        # SC-699: service-account-chat-agentgateway is a reviewed holder of
        # agentgateway-read:studio (granted by chat-agentgateway-client.sh).
        # The exclusivity assertion must accept it without this hook ever
        # resolving the chat client.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:studio|{CHAT_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_chat_holder_on_any_other_read_role_fails_closed(self):
        # The chat allowlist entry is EXACTLY agentgateway-read:studio: the
        # same service account on any other read role is drift or an attack.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{CHAT_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user service-account-chat-agentgateway", result.stderr)

    def test_jarvis_holder_on_the_workspace_role_passes(self):
        # INFRA-477: service-account-jarvis-echo is a reviewed holder of
        # agentgateway-read:workspace (granted by jarvis-echo-client.sh). The
        # exclusivity assertion must accept it without this hook ever
        # resolving the jarvis client.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:workspace|{JARVIS_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_jarvis_holder_on_any_other_read_role_fails_closed(self):
        # The jarvis allowlist entry is EXACTLY agentgateway-read:workspace:
        # the same service account on any other read role is drift or an
        # attack (INFRA-477: security approved read-only calendar access).
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{JARVIS_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user service-account-jarvis-echo", result.stderr)

    def test_enviar_holder_on_the_workspace_role_passes(self):
        # INFRA-676: service-account-hermes-enviar is a reviewed holder of
        # agentgateway-read:workspace (granted by hermes-enviar-client.sh).
        # The exclusivity assertion must accept it, next to the jarvis holder,
        # without this hook ever resolving the hermes-enviar client.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:workspace|{ENVIAR_SA}\n")
                handle.write(f"agentgateway-read:workspace|{JARVIS_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_enviar_holder_on_any_other_read_role_fails_closed(self):
        # The allowlist entry is EXACTLY agentgateway-read:workspace: the same
        # service account on any other read route is drift or an attack.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{ENVIAR_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user service-account-hermes-enviar", result.stderr)

    def test_human_holders_on_the_social_role_pass(self):
        # SC-3805: me@e-dani.com and lays84.mv@gmail.com are reviewed holders
        # of agentgateway-read:social (granted by admin API in the SC-1144 C4
        # session). The exclusivity assertion must accept them: without this
        # entry the next PostSync of the app fails closed on the live realm.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                for username in HUMANOS_USERNAMES:
                    handle.write(f"agentgateway-read:social|{username}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_human_holder_on_any_other_read_role_fails_closed(self):
        # The human allowlist entry is EXACTLY agentgateway-read:social: the
        # same user on any other read route is drift or an attack.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{HUMANOS_USERNAMES[0]}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user me@e-dani.com", result.stderr)

    def test_nova_tienda_holder_on_the_tienda_role_passes(self):
        # INFRA-1245 (verdict INFRA-1248): service-account-nova-hindsight-tienda
        # is a reviewed holder of agentgateway-read:hindsight-tienda (granted by
        # hindsight-reader-client.sh, wave 24). The exclusivity assertion must
        # accept it without this hook ever resolving the Nova client.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                for role in NOVA_TIENDA_SHARED_ROLES:
                    handle.write(f"{role}|{NOVA_TIENDA_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_nova_tienda_holder_on_any_other_read_role_fails_closed(self):
        # The allowlist entry is EXACTLY agentgateway-read:hindsight-tienda: the
        # same service account on any other read route is drift or an attack.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{NOVA_TIENDA_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user service-account-nova-hindsight-tienda", result.stderr)

    def test_nova_claude_personal_holder_on_the_claude_personal_role_passes(self):
        # INFRA-1245: same rule for service-account-nova-hindsight-claude-personal
        # on agentgateway-read:hindsight-claude-personal.
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                for role in NOVA_CLAUDE_PERSONAL_SHARED_ROLES:
                    handle.write(f"{role}|{NOVA_CLAUDE_PERSONAL_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_nova_claude_personal_holder_on_any_other_read_role_fails_closed(self):
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{NOVA_CLAUDE_PERSONAL_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user service-account-nova-hindsight-claude-personal", result.stderr)

    def test_nova_atlassian_holder_on_the_atlassian_role_passes(self):
        # INFRA-1245: same rule for service-account-nova-atlassian on
        # agentgateway-read:atlassian (SC-1282 analisis precedent).
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                for role in NOVA_ATLASSIAN_SHARED_ROLES:
                    handle.write(f"{role}|{NOVA_ATLASSIAN_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed)
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_nova_atlassian_holder_on_any_other_read_role_fails_closed(self):
        def seed(state):
            seed_full_state(state)
            with (state / "users").open("a") as handle:
                handle.write(f"agentgateway-read:picqer|{NOVA_ATLASSIAN_SA}\n")

        result, _, _ = self.run_reconciler(mode="audit", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapped to an unauthorized user service-account-nova-atlassian", result.stderr)

    def test_unauthorized_token_roles_fail_closed(self):
        # A minted agentgateway-mcp token missing agentgateway-write (the 22
        # read roles only) is off-matrix and must abort, in audit mode too.
        result, _, _ = self.run_reconciler(
            mode="audit", seed=seed_full_state, expect_ok=False,
            mcp_off_roles=list(READ_ROLE_NAMES),
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("not exactly the reviewed matrix", result.stderr)

    def test_mcp_token_with_extra_role_fails_closed(self):
        # The comparison is EXACT, never a subset: a role an attacker added to
        # the service account must fail the hook even though the reviewed 23
        # (steady state, flag off) are all present.
        result, _, _ = self.run_reconciler(
            mode="audit", seed=seed_full_state, expect_ok=False,
            mcp_off_roles=MCP_TOKEN_OFF_ROLES + ["create-realm"],
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("not exactly the reviewed matrix", result.stderr)

    def test_pre_flip_token_missing_a_measured_default_fails_closed(self):
        # The 26 are the measured exact set WHILE fullScopeAllowed is true:
        # dropping one of the flattened composites (e.g. a scope-mapping
        # regression) must abort the run BEFORE the flip.
        result, journal, state_files = self.run_reconciler(
            mode="ensure", seed=seed_full_state_fullscope_on, expect_ok=False,
            mcp_on_roles=[role for role in MCP_TOKEN_ON_ROLES if role != "uma_authorization"],
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("not exactly the reviewed matrix", result.stderr)
        self.assertNotIn("update clients/mcp-uuid", journal)
        self.assertEqual("true\n", state_files["fullscope-mcp"])

    def test_openclaw_token_with_travelling_defaults_fails_closed(self):
        # INFRA-45 guard: openclaw measured exactly 7 (fullScopeAllowed=false
        # filters the realm defaults out). If a flip starts shipping the
        # defaults, this assertion must fail closed until re-reviewed.
        result, _, _ = self.run_reconciler(
            mode="audit", seed=seed_full_state, expect_ok=False,
            oc_roles=["cto-office-send"] + OPENCLAW_ROLE_NAMES + TOKEN_DEFAULT_ROLES,
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("not exactly the reviewed matrix", result.stderr)

    def test_ensure_flips_fullscope_off_in_the_fail_closed_order(self):
        # From an empty realm the order must be: map write into the client
        # scope, mint a token and verify the exact 26 (flag still true) BEFORE
        # the flip, then flip, then mint again and verify the exact 23 AFTER
        # the flag is off.
        result, journal, state_files = self.run_reconciler(mode="ensure", seed=None)
        self.assertIn('"fullscope_allowed":false', result.stdout)
        self.assertIn('"tokens_verified":true', result.stdout)
        lines = journal.splitlines()
        mints = [
            i for i, line in enumerate(lines)
            if "config credentials" in line and "--client agentgateway-mcp" in line
        ]
        updates = [i for i, line in enumerate(lines) if line.startswith("update clients/mcp-uuid")]
        scope_create = [
            i for i, line in enumerate(lines)
            if "create clients/mcp-uuid/scope-mappings/realm" in line
        ]
        self.assertEqual(1, len(updates))
        self.assertIn("fullScopeAllowed=false", lines[updates[0]])
        self.assertLess(scope_create[0], updates[0])  # (a) write mapped first
        self.assertLess(mints[0], updates[0])         # (b) 26 verified before flip
        self.assertLess(updates[0], mints[1])         # (d) 23 verified after flip
        self.assertEqual(3, len(mints))               # pre, post, final
        self.assertEqual("false\n", state_files["fullscope-mcp"])

    def test_pre_flip_token_mismatch_blocks_the_flip(self):
        # Scope and grants are complete but fullScope is still true and the
        # minted token (flag on, so the ON set is expected) is off-matrix:
        # the reconciler must abort BEFORE touching fullScopeAllowed, so live
        # traffic never loses roles.
        result, journal, state_files = self.run_reconciler(
            mode="ensure", seed=seed_full_state_fullscope_on, expect_ok=False,
            mcp_on_roles=list(READ_ROLE_NAMES),
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("not exactly the reviewed matrix", result.stderr)
        self.assertNotIn("update clients/mcp-uuid", journal)
        self.assertEqual("true\n", state_files["fullscope-mcp"])

    def test_audit_fails_when_fullscope_is_still_on(self):
        result, _, _ = self.run_reconciler(
            mode="audit", seed=seed_full_state_fullscope_on, expect_ok=False
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("must keep fullScopeAllowed=false", result.stderr)

    def test_mcp_scope_outside_matrix_fails_closed(self):
        # The mcp client scope still rejects anything outside write+22: an
        # extra mapped role widens the reviewed matrix and aborts.
        def seed(state):
            seed_full_state(state)
            with (state / "scope-mcp").open("a") as handle:
                handle.write("some-other-role\n")

        result, _, _ = self.run_reconciler(mode="ensure", seed=seed, expect_ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("widens the reviewed matrix", result.stderr)

    def test_ensure_auto_restores_fullscope_when_post_flip_token_is_off_matrix(self):
        # The flip is the live step (~9465 requests/4h on this SA): if the
        # post-flip mint is not exactly the 23, the reconciler must restore
        # fullScopeAllowed=true (update, read-back, confirmation mint of the
        # exact 26) BEFORE aborting.
        result, journal, state_files = self.run_reconciler(
            mode="ensure", seed=seed_full_state_fullscope_on, expect_ok=False,
            mcp_off_roles=MCP_TOKEN_OFF_ROLES + ["create-realm"],
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("restored to true", result.stderr)
        lines = journal.splitlines()
        updates = [line for line in lines if line.startswith("update clients/mcp-uuid")]
        self.assertEqual(2, len(updates))
        self.assertIn("fullScopeAllowed=false", updates[0])
        self.assertIn("fullScopeAllowed=true", updates[1])
        mints = [i for i, line in enumerate(lines)
                 if "config credentials" in line and "--client agentgateway-mcp" in line]
        self.assertEqual(3, len(mints))  # pre-flip, post-flip, confirmation
        self.assertEqual("true\n", state_files["fullscope-mcp"])

    def test_ensure_does_not_restore_when_flag_was_already_false(self):
        # Steady-state drift is not this run's flip: with the flag already
        # false and an off-matrix token, the run fails closed WITHOUT
        # mutation — restoring true would undo the owned INFRA-45 state.
        result, journal, state_files = self.run_reconciler(
            mode="ensure", seed=seed_full_state, expect_ok=False,
            mcp_off_roles=MCP_TOKEN_OFF_ROLES + ["create-realm"],
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("not exactly the reviewed 24", result.stderr)
        self.assertNotIn("update clients/mcp-uuid", journal)
        self.assertEqual("false\n", state_files["fullscope-mcp"])

    def test_ensure_auto_restore_failure_fails_loud_for_manual_intervention(self):
        # If even the emergency restore is rejected, the hook must abort
        # loudly pointing at manual intervention — never silently leave the
        # token in the broken post-flip shape.
        result, _, state_files = self.run_reconciler(
            mode="ensure", seed=seed_full_state_fullscope_on, expect_ok=False,
            mcp_off_roles=MCP_TOKEN_OFF_ROLES + ["create-realm"],
            extra_env={"FAKE_UPDATE_REJECT_RESTORE": "1"},
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("manual intervention required", result.stderr)
        self.assertEqual("false\n", state_files["fullscope-mcp"])

    def test_fullscope_rollback_mode_restores_true_and_verifies(self):
        result, journal, state_files = self.run_reconciler(
            mode="fullscope-rollback", seed=seed_full_state
        )
        self.assertIn('"mode":"fullscope-rollback"', result.stdout)
        self.assertIn('"tokens_verified":true', result.stdout)
        updates = [line for line in journal.splitlines() if line.startswith("update clients/mcp-uuid")]
        self.assertEqual(1, len(updates))
        self.assertIn("fullScopeAllowed=true", updates[0])
        self.assertEqual("true\n", state_files["fullscope-mcp"])

    def test_fullscope_rollback_fails_closed_on_off_matrix_token(self):
        # The flag is restored first (it is what brings traffic back), but an
        # off-matrix token must still abort loudly afterwards.
        result, _, state_files = self.run_reconciler(
            mode="fullscope-rollback", seed=seed_full_state, expect_ok=False,
            mcp_on_roles=MCP_TOKEN_ON_ROLES + ["some-other-role"],
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("widens the reviewed matrix", result.stderr)
        self.assertEqual("true\n", state_files["fullscope-mcp"])

    def test_fullscope_rollback_tolerates_rolled_back_read_grants(self):
        # If the read grants were already rolled back, the token carries
        # agentgateway-write plus the three measured defaults (which travel
        # with the flag on): accepted, the emergency path stays usable.
        result, _, _ = self.run_reconciler(
            mode="fullscope-rollback", seed=seed_full_state,
            mcp_on_roles=["agentgateway-write"] + TOKEN_DEFAULT_ROLES,
        )
        self.assertIn('"tokens_verified":true', result.stdout)

    def test_fullscope_rollback_fails_closed_when_defaults_do_not_travel(self):
        # Measured (INFRA-46): with fullScopeAllowed=true the three realm
        # defaults travel again. A restored flag whose token lacks them means
        # the flag is not effective for this token — fail closed.
        result, _, state_files = self.run_reconciler(
            mode="fullscope-rollback", seed=seed_full_state, expect_ok=False,
            mcp_on_roles=list(MCP_TOKEN_OFF_ROLES),
        )
        self.assertNotEqual(0, result.returncode)
        self.assertIn("missing the measured realm default", result.stderr)
        self.assertEqual("true\n", state_files["fullscope-mcp"])

    def test_rollback_mode_deletes_read_roles_and_keeps_write_surface(self):
        result, journal, state_files = self.run_reconciler(
            mode="rollback", seed=seed_full_state
        )
        self.assertIn('"roles_deleted":28,"present":false', result.stdout)
        self.assertEqual(28, journal.count("delete roles/agentgateway-read:"))
        self.assertNotIn("delete roles/agentgateway-write", journal)
        self.assertNotIn("agentgateway-read:", state_files.get("roles", ""))
        for role in READ_ROLE_NAMES:
            self.assertNotIn(role, state_files["scope-mcp"].split())
        # The write surface predates this reconciler and stays: while
        # fullScopeAllowed=false it is what keeps write traffic alive.
        # SC-6113: so does the personal route role — not a matrix role (its
        # holder set is the wave-25 hook's), withdrawn only by a reviewed change.
        self.assertEqual(
            f"agentgateway-write\nagentgateway-write:nova\n{PERSONAL_ROLE}\n", state_files["scope-mcp"]
        )
        self.assertIn(PERSONAL_ROLE, state_files["grants-mcp-sa"].split())
        self.assertNotIn(f"delete roles/{PERSONAL_ROLE}", journal)
        self.assertEqual("false\n", state_files["fullscope-mcp"])

    def test_job_is_postsync_nonroot_pinned_and_network_limited(self):
        manifest = (BASE / "agentgateway-read-grants-job.yaml").read_text()
        self.assertIn("argocd.argoproj.io/hook: PostSync", manifest)
        self.assertIn('argocd.argoproj.io/sync-wave: "20"', manifest)
        # 2700s: ~630s measured to the mint path at 500m CPU (INFRA-44) and
        # a >=135s per-mint floor (first 900s attempt died DeadlineExceeded
        # with two mints pending). INFRA-45 raises the path to FOUR mints
        # (pre-flip, post-flip, final, openclaw); 1800s (INFRA-46) only fit
        # it under ~280s per mint, so the budget is 2700s — ~3.6x the
        # measured per-mint floor.
        self.assertIn("activeDeadlineSeconds: 2700", manifest)
        self.assertIn("automountServiceAccountToken: false", manifest)
        self.assertIn("runAsNonRoot: true", manifest)
        self.assertIn("readOnlyRootFilesystem: true", manifest)
        self.assertIn('capabilities: { drop: ["ALL"] }', manifest)
        self.assertIn("quay.io/keycloak/keycloak:26.6.2@sha256:", manifest)
        self.assertIn("app.kubernetes.io/component: agentgateway-read-grants", manifest)
        self.assertNotIn("0.0.0.0/0", manifest)

    def test_kustomize_owns_job_and_script_and_excludes_manual_rollback(self):
        kustomization = (BASE / "kustomization.yaml").read_text()
        rollback = (BASE / "manual" / "agentgateway-read-grants-rollback-job.yaml").read_text()
        self.assertIn("agentgateway-read-grants-job.yaml", kustomization)
        self.assertIn("scripts/agentgateway-read-grants.sh", kustomization)
        self.assertNotIn("manual/agentgateway-read-grants-rollback-job.yaml", kustomization)
        self.assertNotIn("manual/agentgateway-fullscope-rollback-job.yaml", kustomization)
        self.assertIn("value: rollback", rollback)
        self.assertIn("activeDeadlineSeconds: 900", rollback)
        self.assertIn("automountServiceAccountToken: false", rollback)

    def test_manual_fullscope_rollback_job_is_manual_and_hardened(self):
        manifest = (BASE / "manual" / "agentgateway-fullscope-rollback-job.yaml").read_text()
        self.assertIn("value: fullscope-rollback", manifest)
        self.assertIn("keycloak-agentgateway-read-grants", manifest)
        # Applied by hand only: no ArgoCD hook may ever run or delete it.
        self.assertNotIn("argocd.argoproj.io/hook", manifest)
        # Light path (login, resolve, one update, one mint): 900s stays
        # ample — the 2700s budget is for the hook's ~165-call reconcile.
        self.assertIn("activeDeadlineSeconds: 900", manifest)
        self.assertIn("automountServiceAccountToken: false", manifest)
        self.assertIn("runAsNonRoot: true", manifest)
        self.assertIn("readOnlyRootFilesystem: true", manifest)
        self.assertIn("quay.io/keycloak/keycloak:26.6.2@sha256:", manifest)

    def test_openclaw_reconciler_asserts_read_roles_in_its_tokens(self):
        script = (BASE / "scripts" / "openclaw-readonly-clients.sh").read_text()
        for role in OPENCLAW_ROLE_NAMES:
            self.assertIn(role, script)
        self.assertIn("realm roles are not exactly", script)
        # The negative check (no agentgateway-write in the read-only token)
        # stays literal, and the expected mint set stays the measured exact 8:
        # the realm defaults must NOT be folded into this client's assertion.
        self.assertIn('fail "minted read-only token contains ${FORBIDDEN_REALM_ROLE}"', script)
        # The expected mint set stays the measured exact 8 (base + 7 reads):
        # the realm defaults must NOT be folded into this client's assertion.
        self.assertIn(
            'expected_roles="$(printf \'%s\\n%s\\n\' "${REQUIRED_REALM_ROLE}" "${EXPECTED_READ_ROLES}"',
            script,
        )


if __name__ == "__main__":
    unittest.main()
