"""INFRA-247 (INFRA-219 C-1): one source of truth for the reconciled roles.

The reconcilers keep their reviewed matrices as immutable shell constants.
ROLES.yaml must say exactly the same thing about the roles each of them owns:
same role set, same grantees. A change to one without the other fails here.
"""

import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "platform" / "keycloak-next"
SCRIPTS = BASE / "scripts"

sys.path.insert(0, str(SCRIPTS))
import kc_rbac  # noqa: E402

READ_GRANTS = SCRIPTS / "agentgateway-read-grants.sh"
DOMAIN_ROLES = SCRIPTS / "agentgateway-domain-roles.sh"
MCP_SA = "service-account-agentgateway-mcp"
OPENCLAW_SA = "service-account-openclaw-readonly-agentgateway"
CHAT_SA = "service-account-chat-agentgateway"
JARVIS_SA = "service-account-jarvis-echo"
PROBE_SA = "service-account-atlassian-mcp-probe"
CORREO_LECTURA_SA = "service-account-correo-agente-lectura"
ANALISIS_SA = "service-account-analisis"
CORREO_EJECUTOR_SA = "service-account-correo-ejecutor"
# INFRA-1189: the read-only fixture of the write-boundary smoke (granted by
# agentgateway-smoke-operator-client.sh, wave 24, reviewed in this allowlist).
SMOKE_OPERATOR_SA = "service-account-agentgateway-smoke-operator"
# INFRA-1245 (verdict INFRA-1248): three of the five Nova identities are
# reviewed holders of shared route roles (grants owned by
# hindsight-reader-client.sh, wave 24; reviewed in this allowlist).
NOVA_TIENDA_SA = "service-account-nova-hindsight-tienda"
NOVA_CLAUDE_PERSONAL_SA = "service-account-nova-hindsight-claude-personal"
NOVA_ATLASSIAN_SA = "service-account-nova-atlassian"
# INFRA-1748: the orca-pods test instance (granted by
# orca-pods-test-agentgateway-client.sh, wave 24, reviewed in this allowlist).
ORCA_PODS_TEST_SA = "service-account-orca-pods-test-agentgateway"
# INFRA-1776: the orca-pods production instance (granted by
# orca-atlantic-pods-agentgateway-client.sh, wave 24, reviewed in this allowlist).
ORCA_ATLANTIC_PODS_SA = "service-account-orca-atlantic-pods-agentgateway"
# SC-3805: the two reviewed human holders of agentgateway-read:social
# (granted by admin API in the SC-1144 C4 session, outside the reconciler).
HUMANOS_USERNAMES = ["me@e-dani.com", "lays84.mv@gmail.com"]
# INFRA-1180: the reviewed human holder of agentgateway-read:photos (the user
# of the native app photos-ios; granted by photos-app-client.sh, wave 25,
# outside the read-grants matrix). INFRA-1522: qa-sso-test, second human user of
# the app (QA); granted by photos-read-grant-qa.sh, wave 25, same pattern.
PHOTOS_HUMAN_USERNAMES = ["me@e-dani.com", "qa-sso-test"]


def shell_list(path, variable, sep=","):
    match = re.search(rf'^{variable}="([^"]*)"$', path.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise AssertionError(f"{variable} not found in {path.name}")
    return [item for item in match.group(1).split(sep) if item]


def owned_by(catalog, script):
    return {name: entry for name, entry in catalog.items()
            if entry["status"] == "active" and entry["origin"].startswith(script.name)}


class RoleCatalogParityTest(unittest.TestCase):
    def setUp(self):
        self.catalog = kc_rbac.load_role_catalog(BASE / "ROLES.yaml")

    def test_read_grants_matrix_matches_catalog(self):
        reads = shell_list(READ_GRANTS, "EXPECTED_READ_ROLE_NAMES")
        openclaw = shell_list(READ_GRANTS, "EXPECTED_OPENCLAW_READ_ROLE_NAMES")
        chat = shell_list(READ_GRANTS, "EXPECTED_CHAT_READ_ROLE_NAMES")
        jarvis = shell_list(READ_GRANTS, "EXPECTED_JARVIS_READ_ROLE_NAMES")
        probe = shell_list(READ_GRANTS, "EXPECTED_PROBE_READ_ROLE_NAMES")
        correo_lectura = shell_list(READ_GRANTS, "EXPECTED_CORREO_LECTURA_READ_ROLE_NAMES")
        correo_ejecutor = shell_list(READ_GRANTS, "EXPECTED_CORREO_EJECUTOR_READ_ROLE_NAMES")
        analisis = shell_list(READ_GRANTS, "EXPECTED_ANALISIS_READ_ROLE_NAMES")
        humanos = shell_list(READ_GRANTS, "EXPECTED_HUMANOS_READ_ROLE_NAMES")
        photos_human = shell_list(READ_GRANTS, "EXPECTED_PHOTOS_HUMAN_READ_ROLE_NAMES")
        smoke_operator = shell_list(READ_GRANTS, "EXPECTED_SMOKE_OPERATOR_READ_ROLE_NAMES")
        nova_tienda = shell_list(READ_GRANTS, "EXPECTED_NOVA_TIENDA_READ_ROLE_NAMES")
        nova_claude_personal = shell_list(READ_GRANTS, "EXPECTED_NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES")
        nova_atlassian = shell_list(READ_GRANTS, "EXPECTED_NOVA_ATLASSIAN_READ_ROLE_NAMES")
        orca_pods_test = shell_list(READ_GRANTS, "EXPECTED_ORCA_PODS_TEST_READ_ROLE_NAMES")
        self.assertTrue(set(orca_pods_test) <= set(reads))
        orca_atlantic_pods = shell_list(READ_GRANTS, "EXPECTED_ORCA_ATLANTIC_PODS_READ_ROLE_NAMES")
        self.assertTrue(set(orca_atlantic_pods) <= set(reads))
        self.assertTrue(set(correo_lectura) <= set(reads))
        self.assertTrue(set(humanos) <= set(reads))
        self.assertTrue(set(photos_human) <= set(reads))
        self.assertTrue(set(correo_ejecutor) <= set(reads))
        self.assertTrue(set(analisis) <= set(reads))
        self.assertTrue(set(openclaw) <= set(reads))
        self.assertTrue(set(chat) <= set(reads))
        self.assertTrue(set(jarvis) <= set(reads))
        self.assertTrue(set(nova_tienda) <= set(reads))
        self.assertTrue(set(nova_claude_personal) <= set(reads))
        self.assertTrue(set(nova_atlassian) <= set(reads))
        owned = owned_by(self.catalog, READ_GRANTS)
        self.assertEqual(set(owned), set(reads), "roles owned by agentgateway-read-grants.sh")
        for role in reads:
            # SC-699: the chat grantee travels in the read-grants holder
            # allowlist (EXPECTED_CHAT_READ_ROLE_NAMES); the grant itself is
            # owned by chat-agentgateway-client.sh. INFRA-477: same rule for
            # the jarvis-echo grantee (EXPECTED_JARVIS_READ_ROLE_NAMES), the
            # grant owned by jarvis-echo-client.sh.
            expected = (
                {MCP_SA}
                | ({OPENCLAW_SA} if role in openclaw else set())
                | ({CHAT_SA} if role in chat else set())
                | ({JARVIS_SA} if role in jarvis else set())
                # SC-2005/SC-7662: reviewed holders granted outside this
                # reconciler (SC-1834 probe; the secretarias retired).
                | ({PROBE_SA} if role in probe else set())
                # DGX-1218: the two case-agent grantees, grants owned by
                # correo-agente-client.sh.
                | ({CORREO_LECTURA_SA} if role in correo_lectura else set())
                | ({CORREO_EJECUTOR_SA} if role in correo_ejecutor else set())
                # SC-1282: the analysis platform grantee (granted by security
                # in SC-2967, outside this reconciler).
                | ({ANALISIS_SA} if role in analisis else set())
                # SC-3805: the two reviewed human grantees of social (granted
                # by admin API in the SC-1144 C4 session, outside this
                # reconciler).
                | (set(HUMANOS_USERNAMES) if role in humanos else set())
                # INFRA-1180: the reviewed human grantee of photos (the user of
                # the native app photos-ios; grant owned by
                # photos-app-client.sh, wave 25, outside this reconciler).
                | (set(PHOTOS_HUMAN_USERNAMES) if role in photos_human else set())
                # INFRA-1189: the smoke fixture grantee, grant owned by
                # agentgateway-smoke-operator-client.sh.
                | ({SMOKE_OPERATOR_SA} if role in smoke_operator else set())
                # INFRA-1245 (verdict INFRA-1248): the three Nova grantees of
                # shared route roles, grants owned by
                # hindsight-reader-client.sh (wave 24).
                | ({NOVA_TIENDA_SA} if role in nova_tienda else set())
                | ({NOVA_CLAUDE_PERSONAL_SA} if role in nova_claude_personal else set())
                | ({NOVA_ATLASSIAN_SA} if role in nova_atlassian else set())
                # INFRA-1748: the orca-pods test instance, grants owned by
                # orca-pods-test-agentgateway-client.sh (wave 24).
                | ({ORCA_PODS_TEST_SA} if role in orca_pods_test else set())
                # INFRA-1776: the orca-pods production instance, grants owned by
                # orca-atlantic-pods-agentgateway-client.sh (wave 24).
                | ({ORCA_ATLANTIC_PODS_SA} if role in orca_atlantic_pods else set())
            )
            self.assertEqual(set(owned[role]["grantees"]), expected, role)

    def test_domain_roles_matrix_matches_catalog(self):
        roles = shell_list(DOMAIN_ROLES, "EXPECTED_ROLE_NAMES")
        allowed = {}
        for pair in shell_list(DOMAIN_ROLES, "EXPECTED_ALLOWED_SERVICE_ACCOUNTS"):
            role, _, account = pair.partition("=")
            self.assertIn(role, roles, pair)
            allowed.setdefault(role, set()).add(account)
        owned = owned_by(self.catalog, DOMAIN_ROLES)
        self.assertEqual(set(owned), set(roles), "roles owned by agentgateway-domain-roles.sh")
        for role in roles:
            self.assertEqual(set(owned[role]["grantees"]), allowed.get(role, set()), role)

    def test_extractor_reads_the_reviewed_constants(self):
        # Guard against a silent parse: the matrices are non-trivial today.
        self.assertEqual(len(shell_list(READ_GRANTS, "EXPECTED_READ_ROLE_NAMES")), 28)  # SC-6964: + hindsight-arquitectura; SC-4304: + hindsight-codigo, + hindsight-shopify-contenido; INFRA-402: + photos; SC-5492: - brain; SC-5827: - offers
        self.assertEqual(len(shell_list(READ_GRANTS, "EXPECTED_OPENCLAW_READ_ROLE_NAMES")), 6)  # SC-5827: - offers
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_CHAT_READ_ROLE_NAMES"), ["agentgateway-read:studio"])
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_JARVIS_READ_ROLE_NAMES"), ["agentgateway-read:workspace"])
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_PHOTOS_HUMAN_READ_ROLE_NAMES"), ["agentgateway-read:photos"])
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_SMOKE_OPERATOR_READ_ROLE_NAMES"),
                         ["agentgateway-read:social", "agentgateway-read:workspace"])
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_PROBE_READ_ROLE_NAMES"), ["agentgateway-read:atlassian"])
        # INFRA-1245 (verdict INFRA-1248): one reviewed role per Nova holder.
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_NOVA_TIENDA_READ_ROLE_NAMES"), ["agentgateway-read:hindsight-tienda"])
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_NOVA_CLAUDE_PERSONAL_READ_ROLE_NAMES"),
                         ["agentgateway-read:hindsight-claude-personal"])
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_NOVA_ATLASSIAN_READ_ROLE_NAMES"), ["agentgateway-read:atlassian"])
        # INFRA-1748: the orca-pods test instance holds the whole read matrix.
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_ORCA_PODS_TEST_READ_ROLE_NAMES"),
                         shell_list(READ_GRANTS, "EXPECTED_READ_ROLE_NAMES"))
        # INFRA-1776: so does the orca-pods production instance.
        self.assertEqual(shell_list(READ_GRANTS, "EXPECTED_ORCA_ATLANTIC_PODS_READ_ROLE_NAMES"),
                         shell_list(READ_GRANTS, "EXPECTED_READ_ROLE_NAMES"))
        self.assertGreaterEqual(len(shell_list(DOMAIN_ROLES, "EXPECTED_ROLE_NAMES")), 14)
        self.assertEqual(
            len([pair for pair in shell_list(DOMAIN_ROLES, "EXPECTED_ALLOWED_SERVICE_ACCOUNTS")
                 if pair.endswith(("hermes-secretaria", "hermes-secretaria-casa",
                                    "hermes-secretaria-dani", "hermes-secretaria-leila"))]),
            0)  # SC-7662: the secretaria holders retired

    def test_chat_extra_holders_parity_with_domain_roles(self):
        # SC-2029: the chat hook's exclusivity guard tolerates, on
        # write:social/:workspace, exactly the reviewed holders of the
        # domain-roles allowlist that are not its own service account — one
        # source of truth, no silent drift between the two guards.
        # INFRA-676: "its own" roles means the ones the chat hook guards
        # (its ROLE_NAMES). A holder of a role the chat hook never inspects
        # (workspace-envio, inert since SC-7662) is not its business, and
        # copying that pair there would be dead config.
        chat = SCRIPTS / "chat-agentgateway-client.sh"
        extra = set(shell_list(chat, "EXPECTED_REVIEWED_EXTRA_HOLDERS"))
        chat_roles = set(shell_list(chat, "EXPECTED_ROLE_NAMES", sep=" "))
        domain = {
            pair for pair in shell_list(DOMAIN_ROLES, "EXPECTED_ALLOWED_SERVICE_ACCOUNTS")
            if not pair.endswith("=service-account-chat-agentgateway")
            and pair.partition("=")[0] in chat_roles
        }
        self.assertEqual(extra, domain)
        guarded_elsewhere = {
            pair for pair in shell_list(DOMAIN_ROLES, "EXPECTED_ALLOWED_SERVICE_ACCOUNTS")
            if pair.partition("=")[0] not in chat_roles
        }
        self.assertEqual({
            "agentgateway-write:correo-ejecutor=service-account-correo-ejecutor",
            # INFRA-1224/INFRA-1234: the literal /nova route role, held by the
            # shared session-plane SA (grant and client scope ride
            # agentgateway-read-grants.sh; the chat hook never inspects it).
            "agentgateway-write:nova=service-account-agentgateway-mcp",
            # INFRA-1493: the scoped write role of nova-atlassian (grant and
            # client scope ride hindsight-reader-client.sh, wave 24; the chat
            # hook never inspects it).
            "agentgateway-write:atlassian-nova=service-account-nova-atlassian",
        }, guarded_elsewhere)


if __name__ == "__main__":
    unittest.main()
