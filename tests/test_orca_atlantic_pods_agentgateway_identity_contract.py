"""INFRA-1776: la identidad de AgentGateway de la instancia de producción de orca-pods.

Las sesiones de Claude de los pods de workspace de `orca` llegan a las
rutas MCP por el sidecar auth-proxy con el client confidencial
`orca-atlantic-pods-agentgateway`, nunca con el secreto compartido de
agentgateway-mcp (veredicto de security, 16-12-2026). Porta las 28 lecturas de
la matriz de agentgateway-read-grants más agentgateway-read:hindsight-personal
(SC-6113) y ningún agentgateway-write*.

El esqueleto es el compartido de los scoped-clients
(tests/keycloak_scoped_client_testlib.py); aquí la política propia: ningún write,
el conjunto es la matriz entera más personal, y las declaraciones (catálogo,
principales, allowlists de los hooks de lecturas y de personal) lo revisan.
"""
import importlib.util, pathlib, shutil, subprocess, sys, unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "platform" / "keycloak-next"
SCRIPT = BASE / "scripts" / "orca-atlantic-pods-agentgateway-client.sh"
SCRIPTS = BASE / "scripts"

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))
import kc_rbac  # noqa: E402
from keycloak_scoped_client_testlib import ScopedClientContractMixin  # noqa: E402

_spec = importlib.util.spec_from_file_location("verify_principals", SCRIPTS / "verify-principals.py")
verify_principals = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_principals)

CLIENT = "orca-atlantic-pods-agentgateway"
SA = f"service-account-{CLIENT}"
READ_GRANTS = BASE / "scripts" / "agentgateway-read-grants.sh"
PERSONAL = "agentgateway-read:hindsight-personal"


def matrix():
    for line in READ_GRANTS.read_text().splitlines():
        if line.startswith('EXPECTED_READ_ROLE_NAMES="'):
            return line.split('"')[1].split(",")
    raise AssertionError("EXPECTED_READ_ROLE_NAMES not found")


ROLES = sorted(matrix() + [PERSONAL])


class OrcaAtlanticPodsReconcilerTest(ScopedClientContractMixin, unittest.TestCase):
    SCRIPT = SCRIPT
    SCRIPTS = SCRIPTS
    CLIENTS = {CLIENT: ROLES}
    GUARD_CASES = [
        (CLIENT, {"CLIENT_ID": "agentgateway-mcp"}, "unsupported immutable client"),
        (CLIENT, {"MAPPER_NAME": "other"}, "MAPPER_NAME is immutable"),
    ]
    MISSING_CASES = [
        (CLIENT, "agentgateway-read:workspace", "the agentgateway-read-grants hook owns it"),
    ]
    UNREVIEWED_CASES = [
        (CLIENT, "agentgateway-write"),
        (CLIENT, "agentgateway-write:nova"),
        (CLIENT, "agentgateway-read:hindsight-cloudblue"),
    ]
    AUDIT_NO_MAPPER_CLIENT = CLIENT
    ROLLBACK_CLIENT = CLIENT

    def fixed_scope_extra_checks(self, own, script):
        reviewed = own.split(f"{CLIENT})", 1)[1].split(";;", 1)[0]
        self.assertNotIn("agentgateway-write", reviewed)
        self.assertIn('WRITE_ROLE_NAME=""', own)


class OrcaAtlanticPodsManifestContractTest(unittest.TestCase):
    def test_one_hardened_postsync_job(self):
        manifest = (BASE / "orca-atlantic-pods-agentgateway-client.yaml").read_text()
        # No ExternalSecret: Keycloak generates the secret; security copies it
        # to the consumer's 1Password item.
        self.assertNotIn("kind: ExternalSecret", manifest)
        self.assertNotIn("secretKeyRef", manifest)
        self.assertIn("name: keycloak-orca-atlantic-pods-agentgateway-client", manifest)
        self.assertIn(f"name: CLIENT_ID, value: {CLIENT}", manifest)
        self.assertEqual(1, manifest.count("argocd.argoproj.io/hook: PostSync"))
        self.assertEqual(1, manifest.count('argocd.argoproj.io/sync-wave: "24"'))
        self.assertEqual(1, manifest.count("automountServiceAccountToken: false"))
        self.assertEqual(1, manifest.count("readOnlyRootFilesystem: true"))
        self.assertEqual(1, manifest.count('synapse.e-dani.com/agentgateway-m2m-client: "true"'))
        self.assertIn("quay.io/keycloak/keycloak:26.6.2@sha256:", manifest)

    def test_kustomization_owns_job_and_script(self):
        kustomization = (BASE / "kustomization.yaml").read_text()
        self.assertIn("  - orca-atlantic-pods-agentgateway-client.yaml", kustomization)
        block = kustomization.split("name: keycloak-orca-atlantic-pods-agentgateway-client", 1)[1].split("  - name:", 1)[0]
        for entry in ("orca-atlantic-pods-agentgateway-client.sh=scripts/orca-atlantic-pods-agentgateway-client.sh",
                      "kc-admin-common.sh=scripts/kc-admin-common.sh",
                      "keycloak-reconcile-lib.sh=scripts/keycloak-reconcile-lib.sh",
                      "keycloak-scoped-client-lib.sh=scripts/keycloak-scoped-client-lib.sh"):
            self.assertIn(entry, block)

    @unittest.skipUnless(shutil.which("kubectl"), "kubectl is not installed")
    def test_keycloak_kustomization_builds(self):
        result = subprocess.run(["kubectl", "kustomize", str(BASE)], check=True, text=True, capture_output=True)
        self.assertIn("keycloak-orca-atlantic-pods-agentgateway-client", result.stdout)


class OrcaAtlanticPodsCatalogContractTest(unittest.TestCase):
    def setUp(self):
        self.catalog = kc_rbac.load_role_catalog(BASE / "ROLES.yaml")
        self.principals = verify_principals.load_principals(BASE / "PRINCIPALS.md")

    def test_the_identity_holds_exactly_its_reads(self):
        entry = self.principals[SA]
        self.assertEqual(("sa", CLIENT, "activo"), (entry["type"], entry["client"], entry["status"]))
        self.assertIn("INFRA-1776", entry["source"])
        self.assertEqual(sorted(ROLES + ["default-roles-edani"]), sorted(entry["realm_roles"]))
        self.assertFalse([r for r in entry["realm_roles"] if r.startswith("agentgateway-write")])
        granted = sorted(name for name, role in self.catalog.items() if SA in role["grantees"])
        self.assertEqual(sorted(entry["realm_roles"]), granted)

    def test_both_holder_hooks_review_the_identity(self):
        reads = READ_GRANTS.read_text()
        self.assertIn(f'ORCA_ATLANTIC_PODS_SA_USERNAME="{SA}"', reads)
        self.assertIn("ORCA_ATLANTIC_PODS_READ_ROLE_NAMES is immutable", reads)
        personal = (BASE / "scripts" / "agentgateway-hindsight-personal-grants.sh").read_text()
        self.assertIn(SA, personal.split("REVIEWED_SERVICE_ACCOUNTS=", 1)[1].split("\n", 1)[0])


if __name__ == "__main__":
    unittest.main()
