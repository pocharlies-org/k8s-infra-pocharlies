"""INFRA-1984: every PostSync Job of keycloak-next that runs kcadm requests real CPU."""

import pathlib
import re
import shutil
import subprocess
import unittest

BASE = pathlib.Path(__file__).resolve().parents[1] / "platform" / "keycloak-next"


class HookCpuRequestTest(unittest.TestCase):
    def test_the_patch_targets_every_postsync_job(self):
        text = (BASE / "kustomization.yaml").read_text()
        self.assertIn("annotationSelector: argocd.argoproj.io/hook=PostSync", text)
        self.assertRegex(text, r"requests/cpu\n\s+value: 300m")

    def test_the_manual_google_rollback_requests_half_a_cpu(self):
        # Applied by hand in an emergency, outside the kustomize patches.
        job = (BASE / "manual" / "google-broker-link-only-rollback-job.yaml").read_text()
        self.assertIn("requests: { cpu: 500m,", job)

    @unittest.skipUnless(shutil.which("kubectl"), "kubectl is not installed")
    def test_kcadm_hooks_request_at_least_300m_and_domain_roles_500m(self):
        rendered = subprocess.run(["kubectl", "kustomize", str(BASE)], check=True, text=True, capture_output=True).stdout
        hooks = [d for d in re.split(r"(?m)^---\n", rendered)
                 if re.search(r"(?m)^kind: Job$", d) and "argocd.argoproj.io/hook: PostSync" in d
                 and "quay.io/keycloak/keycloak" in d]
        self.assertGreater(len(hooks), 40)
        for hook in hooks:
            cpu = re.search(r"requests:\n\s+cpu: \"?(\w+)", hook)
            name = re.search(r"(?m)^  name: (\S+)", hook).group(1)
            millis = int(cpu.group(1).removesuffix("m"))
            self.assertGreaterEqual(millis, 500 if name == "keycloak-agentgateway-domain-roles" else 300, name)

    @unittest.skipUnless(shutil.which("kubectl"), "kubectl is not installed")
    def test_no_job_requests_more_cpu_than_its_limit(self):
        # The API server rejects such a Job and the whole sync fails on it.
        rendered = subprocess.run(["kubectl", "kustomize", str(BASE)], check=True, text=True, capture_output=True).stdout
        for job in re.split(r"(?m)^---\n", rendered):
            if not re.search(r"(?m)^kind: Job$", job):
                continue
            limit, request = (re.search(kind + r":\n\s+cpu: \"?(\w+)", job) for kind in ("limits", "requests"))
            if limit and request:
                millis = [int(v[:-1]) if v.endswith("m") else int(v) * 1000 for v in (request.group(1), limit.group(1))]
                self.assertLessEqual(millis[0], millis[1], re.search(r"(?m)^  name: (\S+)", job).group(1))


if __name__ == "__main__":
    unittest.main()
