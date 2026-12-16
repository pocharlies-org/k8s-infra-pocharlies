"""La identidad de AgentGateway de cada instancia de orca-pods.

Las sesiones de Claude de los pods de workspace de cada instancia llegan a las rutas MCP por el sidecar
auth-proxy con un client confidencial propio de la instancia, nunca con el secreto compartido de
agentgateway-mcp: `orca-pods-test-agentgateway` (prueba, ns orca-pods-test; veredicto de security de
13-12-2026, INFRA-1748) y `orca-atlantic-pods-agentgateway` (producción, ns orca; veredicto de 16-12-2026,
INFRA-1776). Cada una porta las 28 lecturas de la matriz de agentgateway-read-grants más
agentgateway-read:hindsight-personal (SC-6113) y ningún agentgateway-write*.

El esqueleto es el compartido de los scoped-clients
(tests/keycloak_scoped_client_testlib.py); aquí la política propia: ningún write,
el conjunto es la matriz entera más personal, y las declaraciones (catálogo,
principales, allowlists de los hooks de lecturas y de personal) lo revisan.
"""
import importlib.util, pathlib, shutil, subprocess, sys, unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "platform" / "keycloak-next"
SCRIPTS = BASE / "scripts"

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))
import kc_rbac  # noqa: E402
from keycloak_scoped_client_testlib import ScopedClientContractMixin  # noqa: E402

_spec = importlib.util.spec_from_file_location("verify_principals", SCRIPTS / "verify-principals.py")
verify_principals = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_principals)

READ_GRANTS = BASE / "scripts" / "agentgateway-read-grants.sh"
PERSONAL = "agentgateway-read:hindsight-personal"


def matrix():
    for line in READ_GRANTS.read_text().splitlines():
        if line.startswith('EXPECTED_READ_ROLE_NAMES="'):
            return line.split('"')[1].split(",")
    raise AssertionError("EXPECTED_READ_ROLE_NAMES not found")


ROLES = sorted(matrix() + [PERSONAL])

# (client, ticket que lo declaró, prefijo de las variables en agentgateway-read-grants.sh)
INSTANCIAS = [
    ("orca-pods-test-agentgateway", "INFRA-1748", "ORCA_PODS_TEST"),
    ("orca-atlantic-pods-agentgateway", "INFRA-1776", "ORCA_ATLANTIC_PODS"),
]


def contratos(CLIENT, TICKET, PREFIJO):
    SA = f"service-account-{CLIENT}"

    class Reconciler(ScopedClientContractMixin, unittest.TestCase):
        SCRIPT = SCRIPTS / f"{CLIENT}-client.sh"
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


    class Manifest(unittest.TestCase):
        def test_one_hardened_postsync_job(self):
            manifest = (BASE / f"{CLIENT}-client.yaml").read_text()
            # No ExternalSecret: Keycloak generates the secret; security copies it
            # to the consumer's 1Password item.
            self.assertNotIn("kind: ExternalSecret", manifest)
            self.assertNotIn("secretKeyRef", manifest)
            self.assertIn(f"name: keycloak-{CLIENT}-client", manifest)
            self.assertIn(f"name: CLIENT_ID, value: {CLIENT}", manifest)
            self.assertEqual(1, manifest.count("argocd.argoproj.io/hook: PostSync"))
            self.assertEqual(1, manifest.count('argocd.argoproj.io/sync-wave: "24"'))
            self.assertEqual(1, manifest.count("automountServiceAccountToken: false"))
            self.assertEqual(1, manifest.count("readOnlyRootFilesystem: true"))
            self.assertEqual(1, manifest.count('synapse.e-dani.com/agentgateway-m2m-client: "true"'))
            self.assertIn("quay.io/keycloak/keycloak:26.6.2@sha256:", manifest)

        def test_kustomization_owns_job_and_script(self):
            kustomization = (BASE / "kustomization.yaml").read_text()
            self.assertIn(f"  - {CLIENT}-client.yaml", kustomization)
            block = kustomization.split(f"name: keycloak-{CLIENT}-client", 1)[1].split("  - name:", 1)[0]
            for entry in (f"{CLIENT}-client.sh=scripts/{CLIENT}-client.sh",
                          "kc-admin-common.sh=scripts/kc-admin-common.sh",
                          "keycloak-reconcile-lib.sh=scripts/keycloak-reconcile-lib.sh",
                          "keycloak-scoped-client-lib.sh=scripts/keycloak-scoped-client-lib.sh"):
                self.assertIn(entry, block)

        @unittest.skipUnless(shutil.which("kubectl"), "kubectl is not installed")
        def test_keycloak_kustomization_builds(self):
            result = subprocess.run(["kubectl", "kustomize", str(BASE)], check=True, text=True, capture_output=True)
            self.assertIn(f"keycloak-{CLIENT}-client", result.stdout)


    class Catalog(unittest.TestCase):
        def setUp(self):
            self.catalog = kc_rbac.load_role_catalog(BASE / "ROLES.yaml")
            self.principals = verify_principals.load_principals(BASE / "PRINCIPALS.md")

        def test_the_identity_holds_exactly_its_reads(self):
            entry = self.principals[SA]
            self.assertEqual(("sa", CLIENT, "activo"), (entry["type"], entry["client"], entry["status"]))
            self.assertIn(TICKET, entry["source"])
            self.assertEqual(sorted(ROLES + ["default-roles-edani"]), sorted(entry["realm_roles"]))
            self.assertFalse([r for r in entry["realm_roles"] if r.startswith("agentgateway-write")])
            granted = sorted(name for name, role in self.catalog.items() if SA in role["grantees"])
            self.assertEqual(sorted(entry["realm_roles"]), granted)

        def test_both_holder_hooks_review_the_identity(self):
            reads = READ_GRANTS.read_text()
            self.assertIn(f'{PREFIJO}_SA_USERNAME="{SA}"', reads)
            self.assertIn(f"{PREFIJO}_READ_ROLE_NAMES is immutable", reads)
            personal = (BASE / "scripts" / "agentgateway-hindsight-personal-grants.sh").read_text()
            self.assertIn(SA, personal.split("REVIEWED_SERVICE_ACCOUNTS=", 1)[1].split("\n", 1)[0])

    return Reconciler, Manifest, Catalog


for _client, _ticket, _prefijo in INSTANCIAS:
    _nombre = "".join(p.capitalize() for p in _client.removesuffix("-agentgateway").split("-"))
    for _cls in contratos(_client, _ticket, _prefijo):
        _cls.__name__ = _cls.__qualname__ = f"{_nombre}{_cls.__name__}Test"
        globals()[_cls.__name__] = _cls
del _cls


if __name__ == "__main__":
    unittest.main()
