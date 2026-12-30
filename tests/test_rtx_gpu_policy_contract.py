"""SC-7014: contract of the rtx-gpu-tenants-only ClusterPolicy.

The RTX 3080 Ti of `ubuntu` is time-sliced with no memory isolation, so only its listed
tenants get a GPU there (SC-6997: a fifth load filled the card and hindsight-decision died
of OOM). The behaviour of the rule is exercised by tests/kyverno/rtx-gpu/run-offline.sh
(Kyverno CLI, one fixture per case); this file pins the shape that must not drift: Enforce,
admission only, failurePolicy Ignore (house pattern), no autogen (the Pod rule judges the
creator), the one rule, the tenants that hold a slot, and every fixture present.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
POLICIES = ROOT / "platform" / "kyverno" / "policies.yaml"
FIXTURES = ROOT / "tests" / "kyverno" / "rtx-gpu"
NAME = "rtx-gpu-tenants-only"


def policy():
    for doc in yaml.safe_load_all(POLICIES.read_text()):
        if doc and doc.get("kind") == "ClusterPolicy" and doc["metadata"]["name"] == NAME:
            return doc
    raise AssertionError(f"ClusterPolicy {NAME} missing from policies.yaml")


class TestRtxGpuPolicyContract(unittest.TestCase):
    def test_enforce_admission_only_without_autogen(self):
        pol = policy()
        self.assertEqual(pol["spec"]["validationFailureAction"], "Enforce")
        self.assertIs(pol["spec"]["admission"], True)
        self.assertIs(pol["spec"]["background"], False)
        self.assertEqual(pol["spec"]["webhookConfiguration"]["failurePolicy"], "Ignore")
        self.assertEqual(pol["metadata"]["annotations"]["pod-policies.kyverno.io/autogen-controllers"], "none")

    def test_one_rule_on_pod_create_naming_the_ticket(self):
        rules = policy()["spec"]["rules"]
        self.assertEqual([r["name"] for r in rules], ["rtx-gpu-pods-only-for-listed-tenants"])
        self.assertEqual(rules[0]["match"]["any"][0]["resources"], {"kinds": ["Pod"], "operations": ["CREATE"]})
        self.assertIn("SC-7014", rules[0]["validate"]["message"])

    def test_the_slot_tenants_stay_listed(self):
        context = {c["name"]: c["variable"] for c in policy()["spec"]["rules"][0]["context"]}
        tenants = context["tenants"]["value"]
        for tenant in ("hindsight/hindsight-decision", "hindsight/hindsight-embed",
                       "hindsight/hindsight-rerank", "llm/omnivoice-tts-nvfp4", "llm/stt-turbo"):
            self.assertIn(tenant, tenants)
        # 30-12-2026: bge runs on the CPU of ubuntu, not on the card.
        self.assertFalse({"llm/bge-m3-embedding", "llm/bge-reranker"} & set(tenants))

    def test_incident_and_bypass_fixtures_exist(self):
        for name in ("deny-incident-pod", "deny-forged-tenant-pod", "deny-runtimeclass-only-pod",
                     "deny-env-only-pod", "deny-unpinned-pod", "deny-tolerating-pinned-pod",
                     "allow-tenant-decision-pod", "allow-tenant-nova-avatar-pod",
                     "allow-gpu-operator-ds-pod", "allow-gpu-operator-cuda-validator-pod",
                     "allow-spark-pod", "allow-cpu-pod",
                     # SC-7055: a required nodeAffinity that names ubuntu is judged too
                     "deny-affinity-pinned-pod", "deny-unlisted-gpu-daemonset-pod",
                     "allow-spark-affinity-pod"):
            path = FIXTURES / f"{name}.yaml"
            self.assertTrue(path.is_file(), path)
            self.assertTrue(path.read_text().startswith("# user: "), path)


if __name__ == "__main__":
    unittest.main()
