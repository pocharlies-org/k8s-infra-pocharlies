"""El runner de publicar la extension de agent-jake ve pods y hace exec en `agentjake-browser`, y nada mas."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from arc_rbac_testlib import by_kind, documents  # noqa: E402

RBAC_PATH = ROOT / "platform" / "arc" / "rbac-publicar-extension.yaml"
NAME = "arc-publicar-extension"


class ArcPublicarExtensionRbacContractTest(unittest.TestCase):
    def test_nothing_but_one_role_and_its_binding(self):
        self.assertEqual([d["kind"] for d in documents(RBAC_PATH)], ["Role", "RoleBinding"])

    def test_role_is_only_pods_and_exec_in_agentjake_browser(self):
        role = by_kind(RBAC_PATH, "Role", NAME)
        self.assertEqual(role["metadata"]["namespace"], "agentjake-browser")
        self.assertEqual(
            role["rules"],
            [
                {"apiGroups": [""], "resources": ["pods"], "verbs": ["get", "list"]},
                {"apiGroups": [""], "resources": ["pods/exec"], "verbs": ["create", "get"]},
            ],
        )

    def test_only_the_deploy_pool_is_bound(self):
        binding = by_kind(RBAC_PATH, "RoleBinding", NAME)
        self.assertEqual(binding["metadata"]["namespace"], "agentjake-browser")
        self.assertEqual(binding["roleRef"]["name"], NAME)
        self.assertEqual(
            binding["subjects"],
            [{"kind": "ServiceAccount", "name": "arc-k8s-despliegue-gha-rs-no-permission", "namespace": "arc-runners"}],
        )

    def test_rbac_is_delivered_by_argocd(self):
        self.assertIn("platform/arc/rbac-publicar-extension.yaml", (ROOT / "kustomization.yaml").read_text())


if __name__ == "__main__":
    unittest.main()
