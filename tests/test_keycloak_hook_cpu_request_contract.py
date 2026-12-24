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
        self.assertRegex(text, r"requests/cpu\n\s+value: 500m")

    @unittest.skipUnless(shutil.which("kubectl"), "kubectl is not installed")
    def test_every_kcadm_hook_requests_half_a_cpu(self):
        rendered = subprocess.run(["kubectl", "kustomize", str(BASE)], check=True, text=True, capture_output=True).stdout
        hooks = [d for d in re.split(r"(?m)^---\n", rendered)
                 if re.search(r"(?m)^kind: Job$", d) and "argocd.argoproj.io/hook: PostSync" in d
                 and "quay.io/keycloak/keycloak" in d]
        self.assertGreater(len(hooks), 40)
        for hook in hooks:
            cpu = re.search(r"requests:\n\s+cpu: \"?(\w+)", hook)
            self.assertEqual(cpu and cpu.group(1), "500m", re.search(r"(?m)^  name: (\S+)", hook).group(1))


if __name__ == "__main__":
    unittest.main()
