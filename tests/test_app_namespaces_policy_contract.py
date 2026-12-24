"""INFRA-1982: messages y company-crm no piden secretos ajenos ni pods con acceso al nodo.

El comportamiento lo ejercita tests/kyverno/app-namespaces/ (CLI de Kyverno, offline);
aquí se fija la forma que no debe derivar: Enforce en esos dos namespaces.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
NAMESPACES = ["messages", "company-crm"]


def policy(name):
    for doc in yaml.safe_load_all((ROOT / "platform" / "kyverno" / "policies.yaml").read_text()):
        if doc and doc.get("kind") == "ClusterPolicy" and doc["metadata"]["name"] == name:
            return doc
    raise AssertionError(f"ClusterPolicy {name} missing from policies.yaml")


class TestAppNamespacesPolicyContract(unittest.TestCase):
    def assert_enforced(self, rule):
        self.assertEqual(rule["match"]["any"][0]["resources"]["namespaces"], NAMESPACES)
        self.assertEqual(rule["validate"]["failureAction"], "Enforce")
        self.assertIs(rule["validate"]["allowExistingViolations"], False)
        self.assertNotIn("exclude", rule)

    def test_externalsecret_allowlist(self):
        spec = policy("externalsecret-app-namespaces-allowlist")["spec"]
        self.assertEqual(spec["webhookConfiguration"]["failurePolicy"], "Fail")
        self.assertEqual([r["name"] for r in spec["rules"]], ["only-known-keys"])
        self.assert_enforced(spec["rules"][0])

    def test_no_host_access(self):
        rules = {r["name"]: r for r in policy("disallow-privileged-containers")["spec"]["rules"]}
        self.assert_enforced(rules["no-host-access"])
        self.assertEqual(rules["no-host-access"]["match"]["any"][0]["resources"]["kinds"], ["Pod"])


if __name__ == "__main__":
    unittest.main()
