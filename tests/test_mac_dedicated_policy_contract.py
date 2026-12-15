"""INFRA-1794: contract of the mac-dedicated-only ClusterPolicy.

The MacBooks are k3s nodes and run only what Dani enables (15-12-2026). The rule's
behaviour is exercised by tests/kyverno/mac/run-offline.sh (Kyverno CLI, one fixture per
case); this file pins the shape that must not drift: Enforce, admission only, no autogen,
the three Mac node names and every fixture present.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
POLICIES = ROOT / "platform" / "kyverno" / "policies.yaml"
FIXTURES = ROOT / "tests" / "kyverno" / "mac"
NAME = "mac-dedicated-only"
MACS = ("mac-casa", "mac-air", "mac-cb")


def policy():
    for doc in yaml.safe_load_all(POLICIES.read_text()):
        if doc and doc.get("kind") == "ClusterPolicy" and doc["metadata"]["name"] == NAME:
            return doc
    raise AssertionError(f"ClusterPolicy {NAME} missing from policies.yaml")


class TestMacDedicatedPolicyContract(unittest.TestCase):
    def test_enforce_admission_only_without_autogen(self):
        pol = policy()
        self.assertEqual(pol["spec"]["validationFailureAction"], "Enforce")
        self.assertIs(pol["spec"]["background"], False)
        self.assertEqual(pol["metadata"]["annotations"]["pod-policies.kyverno.io/autogen-controllers"], "none")

    def test_one_pod_rule_naming_every_mac(self):
        rules = policy()["spec"]["rules"]
        self.assertEqual([r["name"] for r in rules], ["mac-pods-only-when-authorized"])
        mac = next(c for c in rules[0]["context"] if c["name"] == "mac")["variable"]["jmesPath"]
        for node in MACS:
            self.assertIn(f"'{node}'", mac)
        allowed = next(c for c in rules[0]["context"] if c["name"] == "allowed")["variable"]["jmesPath"]
        self.assertIn("orca-pods/mac-workspace", allowed)

    def test_fixtures_cover_allow_and_deny(self):
        names = {p.stem for p in FIXTURES.glob("*.yaml")}
        for f in ("allow-orca-mac-workspace", "allow-kube-system-daemonset-pod", "allow-local-path-helper",
                  "deny-hand-pod-tolerating-mac", "deny-pod-bound-by-nodename", "deny-mac-label-from-a-person",
                  "deny-orca-workspace-without-mac-label"):
            self.assertIn(f, names)


if __name__ == "__main__":
    unittest.main()
