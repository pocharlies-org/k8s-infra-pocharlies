"""INFRA-1994: el hook de los runners mata el job de un PR de fork (platform/arc/hook-fork.yaml)."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

HOOK = Path(__file__).resolve().parents[1] / "platform/arc/hook-fork.yaml"
REPO = "pocharlies-org/k8s-infra-pocharlies"


def _pr(head):
    return {"pull_request": {"head": {"repo": head and {"full_name": head}}}}


class ArcForkHookTest(unittest.TestCase):
    def _run(self, event):
        script = yaml.safe_load(HOOK.read_text())["data"]["job-started.sh"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "event.json")
            if event is not None:
                path.write_text(event if isinstance(event, str) else json.dumps(event))
            # El bash de fuera hace de Runner.Worker: el hook mata a su padre.
            return subprocess.run(
                ["bash", "-c", 'bash -e -o pipefail -c "$1"; echo SIGUE', "worker", script],
                env={**os.environ, "GITHUB_EVENT_PATH": str(path), "GITHUB_REPOSITORY": REPO},
                capture_output=True,
                text=True,
            )

    def test_own_branch_and_other_events_pass(self) -> None:
        for event in (_pr(REPO), {"ref": "refs/heads/main"}):
            result = self._run(event)
            self.assertEqual((result.returncode, result.stdout), (0, "SIGUE\n"), event)

    def test_fork_and_unreadable_event_kill_the_worker(self) -> None:
        for event in (_pr("intruso/k8s-infra-pocharlies"), _pr(None), "", "no es json", None):
            result = self._run(event)
            self.assertEqual(result.returncode, -9, event)
            self.assertNotIn("SIGUE", result.stdout)


if __name__ == "__main__":
    unittest.main()
