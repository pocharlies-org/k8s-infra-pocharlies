"""Contrato de INFRA-1407 (P1 de INFRA-1405): el runner del guard de manifiestos lee CRDs y nada más.

Dos guardas, ambas leídas del YAML (sin clúster, como tests/test_arc_openclaw_networkpolicy_contract.py):

1. El RBAC es de SOLO LECTURA sobre un único recurso, ligado a la identidad del scale set
   `arc-manifestguard`, y llega al clúster por ArgoCD (está en el kustomization de la raíz). Es la
   frontera de privilegios de la épica: un verbo de escritura añadido aquí, o un segundo recurso,
   debe romper la CI.
2. La NetworkPolicy del pool abre SOLO la API de Kubernetes (pre-DNAT y post-DNAT). Si alguien
   añade un `0.0.0.0/0` o la tailnet entera, el job del guard volvería a poder hablar con el :19900
   del x86: eso es exactamente lo que la NetworkPolicy de arc-runners existe para evitar.
"""

import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from arc_rbac_testlib import by_kind, documents, egress_by_cidr  # noqa: E402

RBAC_PATH = ROOT / "platform" / "arc" / "rbac-manifestguard.yaml"
POLICY_PATH = ROOT / "networking" / "arc-runners" / "networkpolicy.yaml"

SA_NAME = "arc-manifestguard-cr-reader"
API_ENDPOINTS = {"100.107.21.89/32", "100.71.117.127/32", "100.75.189.75/32"}
WRITE_VERBS = {"create", "update", "patch", "delete", "deletecollection", "*"}


class ArcManifestguardRbacContractTest(unittest.TestCase):
    def test_service_account_lives_in_arc_runners(self):
        sa = by_kind(RBAC_PATH, "ServiceAccount", SA_NAME)
        self.assertEqual(sa["metadata"]["namespace"], "arc-runners")

    def test_cluster_role_is_read_only_on_the_crd_resource_alone(self):
        role = by_kind(RBAC_PATH, "ClusterRole", SA_NAME)
        rules = role["rules"]
        self.assertEqual(len(rules), 1, "el guard no necesita ningún otro recurso")
        rule = rules[0]
        self.assertEqual(rule["apiGroups"], ["apiextensions.k8s.io"])
        self.assertEqual(rule["resources"], ["customresourcedefinitions"])
        self.assertEqual(set(rule["verbs"]), {"get", "list", "watch"})
        self.assertFalse(set(rule["verbs"]) & WRITE_VERBS)

    def test_cluster_role_binding_binds_only_that_service_account(self):
        binding = by_kind(RBAC_PATH, "ClusterRoleBinding", SA_NAME)
        self.assertEqual(
            binding["roleRef"],
            {
                "apiGroup": "rbac.authorization.k8s.io",
                "kind": "ClusterRole",
                "name": SA_NAME,
            },
        )
        # cluster-scoped: un RoleBinding no otorga acceso a customresourcedefinitions.
        self.assertEqual(
            binding["subjects"],
            [{"kind": "ServiceAccount", "name": SA_NAME, "namespace": "arc-runners"}],
        )

    def test_rbac_is_delivered_by_argocd_not_by_hand(self):
        kustomization = (ROOT / "kustomization.yaml").read_text()
        self.assertIn("platform/arc/rbac-manifestguard.yaml", kustomization)


class ArcManifestguardNetworkPolicyContractTest(unittest.TestCase):
    def _policy(self):
        return next(
            doc
            for doc in documents(POLICY_PATH)
            if doc.get("kind") == "NetworkPolicy"
            and doc.get("metadata", {}).get("name") == "arc-manifestguard-cluster-egress"
        )

    def test_policy_selects_only_the_manifestguard_pool(self):
        policy = self._policy()
        self.assertEqual(
            policy["spec"]["podSelector"],
            {"matchLabels": {"actions.github.com/scale-set-name": "arc-manifestguard"}},
        )
        self.assertEqual(policy["spec"]["policyTypes"], ["Egress"])

    def test_policy_opens_only_the_kubernetes_api(self):
        by_cidr = egress_by_cidr(self._policy())
        self.assertEqual(
            by_cidr,
            {
                # pre-DNAT: la ClusterIP del service `kubernetes`.
                "10.43.0.0/16": {("TCP", 443)},
                # post-DNAT: los endpoints hostNetwork del API server.
                **{cidr: {("TCP", 6443)} for cidr in API_ENDPOINTS},
            },
        )
        self.assertNotIn("0.0.0.0/0", by_cidr)
        self.assertNotIn("100.64.0.0/10", by_cidr)
        # El x86 (el :19900 sin auth que motivó la baseline) sigue fuera del pool.
        self.assertNotIn("100.83.56.98/32", by_cidr)


if __name__ == "__main__":
    unittest.main()
