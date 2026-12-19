"""Contrato de INFRA-1814 (security, 19-12-2026): el runner del calentamiento de digest crea,
lee y borra pods en `llm` y nada mas.

Dos guardas, ambas leidas del YAML (sin cluster, como tests/test_arc_manifestguard_rbac_contract.py):

1. El RBAC es un Role en `llm` con un solo recurso y tres verbos, ligado a la identidad del scale
   set `arc-llm-cache` (SA `arc-llm-cache-warm`). Un verbo de mas (`list`, `watch`, `update`,
   `patch`), un recurso de mas (`secrets`, `pods/exec`, `jobs`) o otro sujeto debe romper la CI.
2. La NetworkPolicy del pool abre SOLO la API de Kubernetes (pre-DNAT y post-DNAT). Si alguien
   anade un `0.0.0.0/0`, la tailnet o el x86, el runner podria hablar con el :19900 o con otros
   servicios del cluster: eso es lo que la NetworkPolicy de arc-runners existe para evitar.
"""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RBAC_PATH = ROOT / "platform" / "arc" / "rbac-llm-cache-warm.yaml"
POLICY_PATH = ROOT / "networking" / "arc-runners" / "networkpolicy.yaml"

SA_NAME = "arc-llm-cache-warm"
API_ENDPOINTS = {"100.107.21.89/32", "100.71.117.127/32", "100.75.189.75/32"}


def _documents(path):
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc]


def _by_kind(kind, name=None):
    for doc in _documents(RBAC_PATH):
        if doc.get("kind") == kind and (name is None or doc["metadata"]["name"] == name):
            return doc
    raise AssertionError(f"{kind} {name} no existe en {RBAC_PATH.relative_to(ROOT)}")


class ArcLlmCacheRbacContractTest(unittest.TestCase):
    def test_service_account_lives_in_arc_runners(self):
        sa = _by_kind("ServiceAccount", SA_NAME)
        self.assertEqual(sa["metadata"]["namespace"], "arc-runners")

    def test_role_is_only_pods_create_get_delete_in_llm(self):
        role = _by_kind("Role", SA_NAME)
        self.assertEqual(role["metadata"]["namespace"], "llm")
        rules = role["rules"]
        self.assertEqual(len(rules), 1, "el calentamiento no necesita ningun otro recurso")
        rule = rules[0]
        self.assertEqual(rule["apiGroups"], [""])
        self.assertEqual(rule["resources"], ["pods"])
        self.assertEqual(set(rule["verbs"]), {"create", "get", "delete"})
        # get/delete por nombre; sin listar ni observar pods del namespace.
        self.assertFalse({"list", "watch", "update", "patch", "*"} & set(rule["verbs"]))

    def test_role_binding_binds_only_that_service_account(self):
        binding = _by_kind("RoleBinding", SA_NAME)
        self.assertEqual(binding["metadata"]["namespace"], "llm")
        self.assertEqual(
            binding["roleRef"],
            {
                "apiGroup": "rbac.authorization.k8s.io",
                "kind": "Role",
                "name": SA_NAME,
            },
        )
        self.assertEqual(
            binding["subjects"],
            [{"kind": "ServiceAccount", "name": SA_NAME, "namespace": "arc-runners"}],
        )

    def test_rbac_does_not_touch_the_shared_arc_k8s_identity(self):
        subjects = {
            subject["name"]
            for doc in _documents(RBAC_PATH)
            for subject in doc.get("subjects", [])
        }
        self.assertEqual(subjects, {SA_NAME})
        self.assertNotIn("arc-k8s-gha-rs-no-permission", subjects)

    def test_rbac_is_delivered_by_argocd_not_by_hand(self):
        kustomization = (ROOT / "kustomization.yaml").read_text()
        self.assertIn("platform/arc/rbac-llm-cache-warm.yaml", kustomization)


class ArcLlmCacheNetworkPolicyContractTest(unittest.TestCase):
    def _policy(self):
        return next(
            doc
            for doc in _documents(POLICY_PATH)
            if doc.get("kind") == "NetworkPolicy"
            and doc.get("metadata", {}).get("name") == "arc-llm-cache-cluster-egress"
        )

    def test_policy_selects_only_the_llm_cache_pool(self):
        policy = self._policy()
        self.assertEqual(
            policy["spec"]["podSelector"],
            {"matchLabels": {"actions.github.com/scale-set-name": "arc-llm-cache"}},
        )
        self.assertEqual(policy["spec"]["policyTypes"], ["Egress"])

    def test_policy_opens_only_the_kubernetes_api(self):
        by_cidr = {}
        for rule in self._policy()["spec"]["egress"]:
            ports = {(port["protocol"], port["port"]) for port in rule.get("ports", [])}
            for target in rule["to"]:
                cidr = target["ipBlock"]["cidr"]
                by_cidr.setdefault(cidr, set()).update(ports)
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
        self.assertNotIn("100.83.56.98/32", by_cidr)


if __name__ == "__main__":
    unittest.main()
