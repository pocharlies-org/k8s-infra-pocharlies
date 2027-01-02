"""SC-5907 + INFRA-2489: contract of the job-ttl-default ClusterPolicy.

Every Job admitted without a ttl gets one: ArgoCD/Helm hooks 600 s (a synapse2 sync
launches ~28 hook Jobs at once, and sauvage's flannel podCIDR is a /24 whose IPs
Completed pods keep until deleted), any other untracked Job 1800 s. ArgoCD-tracked
Jobs that are not hooks stay without ttl (a TTL'd synced Job is re-created and re-run
by selfHeal). Behaviour is exercised by tests/kyverno/job-ttl/ (Kyverno CLI, offline);
this pins what must not drift: admission only with failurePolicy Ignore, add-only
anchors, and no more reaper.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
POLICIES = ROOT / "platform" / "kyverno" / "policies.yaml"
NAME = "job-ttl-default"
FIXTURES = ROOT / "tests" / "kyverno" / "job-ttl"


def policy():
    for doc in yaml.safe_load_all(POLICIES.read_text()):
        if doc and doc.get("kind") == "ClusterPolicy" and doc["metadata"]["name"] == NAME:
            return doc
    raise AssertionError(f"ClusterPolicy {NAME} missing from policies.yaml")


def rule(name):
    for r in policy()["spec"]["rules"]:
        if r["name"] == name:
            return r
    raise AssertionError(f"rule {name} missing from {NAME}")


def ttl(name):
    return rule(name)["mutate"]["patchStrategicMerge"]["spec"]["+(ttlSecondsAfterFinished)"]


class TestJobTtlDefaultPolicyContract(unittest.TestCase):
    def test_admission_only_ignore(self):
        spec = policy()["spec"]
        self.assertIs(spec["admission"], True)
        self.assertIs(spec["background"], False)
        self.assertEqual(spec["webhookConfiguration"]["failurePolicy"], "Ignore")

    def test_hooks_get_short_ttl(self):
        r = rule("ttl-hooks")
        res = r["match"]["any"][0]["resources"]
        self.assertEqual(res["operations"], ["CREATE"])
        self.assertEqual(res["kinds"], ["Job"])
        cond = r["preconditions"]["any"][0]
        self.assertIn("argocd.argoproj.io/hook", cond["key"])
        self.assertIn("helm.sh/hook", cond["key"])
        self.assertEqual(cond["operator"], "NotEquals")
        self.assertEqual(cond["value"], "")
        self.assertEqual(ttl("ttl-hooks"), 600)

    def test_other_untracked_jobs_get_default_ttl(self):
        r = rule("ttl-default")
        res = r["match"]["any"][0]["resources"]
        self.assertEqual(res["operations"], ["CREATE"])
        self.assertEqual(res["kinds"], ["Job"])
        conds = r["preconditions"]["all"]
        keys = " ".join(c["key"] for c in conds)
        self.assertIn("argocd.argoproj.io/tracking-id", keys)
        self.assertIn("argocd.argoproj.io/hook", keys)
        self.assertIn("helm.sh/hook", keys)
        self.assertTrue(all(c["operator"] == "Equals" and c["value"] == "" for c in conds))
        self.assertEqual(ttl("ttl-default"), 1800)

    def test_ttls_fit_the_24_pod_cidr_with_headroom(self):
        # INFRA-2489: sauvage has a /24 flannel subnet (254 IPs) and max-pods=200, but
        # Completed pods do not count for max-pods and keep their IP. Hooks must be
        # gone well before another sync and finished Jobs within half an hour.
        self.assertLessEqual(ttl("ttl-hooks"), 600)
        self.assertLessEqual(ttl("ttl-default"), 1800)

    def test_add_only_anchor_never_overrides_owner_ttl(self):
        for name in ("ttl-hooks", "ttl-default"):
            patch = rule(name)["mutate"]["patchStrategicMerge"]["spec"]
            self.assertEqual(list(patch), ["+(ttlSecondsAfterFinished)"])

    def test_offline_fixtures_pin_the_behaviour(self):
        names = sorted(p.name for p in FIXTURES.glob("ttl-*.yaml"))
        self.assertEqual(
            names,
            [
                "ttl-0-owner-ttl-hook.yaml",
                "ttl-1800-cronjob-job.yaml",
                "ttl-3600-owner-ttl-cronjob.yaml",
                "ttl-600-argocd-hook.yaml",
                "ttl-600-helm-hook.yaml",
                "ttl-none-argocd-tracked.yaml",
            ],
        )
        self.assertTrue((FIXTURES / "run-offline.sh").is_file())

    def test_reaper_is_gone(self):
        self.assertFalse((ROOT / "kubernetes" / "workloads" / "sauvage-pod-reaper.yaml").exists())
        self.assertNotIn("sauvage-pod-reaper", (ROOT / "kustomization.yaml").read_text())


if __name__ == "__main__":
    unittest.main()
