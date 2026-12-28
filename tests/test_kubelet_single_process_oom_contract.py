"""INFRA-2000: the drop-in is in git for ubuntu and atlantic; atlantic is opt-in."""
from pathlib import Path
import unittest

import yaml


ANSIBLE = Path(__file__).resolve().parents[1] / "ansible"


def load(path: str):
    return yaml.safe_load((ANSIBLE / path).read_text(encoding="utf-8"))


class KubeletSingleProcessOomContract(unittest.TestCase):
    def test_drop_in_enables_the_setting(self):
        conf = load("roles/k3s_worker/files/10-single-process-oom-kill.conf")
        self.assertEqual(conf["kind"], "KubeletConfiguration")
        self.assertIs(conf["singleProcessOOMKill"], True)

    def test_both_orca_nodes_keep_it_on_reinstall(self):
        for node in ("ubuntu", "atlantic"):
            self.assertIs(load(f"playbooks/host_vars/{node}.yml")["k3s_single_process_oom_kill"], True)

    def test_default_run_never_touches_atlantic(self):
        (play,) = load("playbooks/kubelet-single-process-oom.yml")
        self.assertEqual(play["hosts"], "{{ node | default('ubuntu') }}")
        self.assertEqual(play["serial"], 1)


class NodeDiskCleanupContract(unittest.TestCase):
    """INFRA-2291: unused images expire after 24 h; atlantic restarts only on request."""

    def test_drop_in_expires_unused_images(self):
        conf = load("roles/k3s_worker/files/20-image-max-age.conf")
        self.assertEqual(conf["kind"], "KubeletConfiguration")
        self.assertEqual(conf["imageMaximumGCAge"], "24h")

    def test_default_run_never_restarts_atlantic(self):
        images, _journal = load("playbooks/node-disk-cleanup.yml")
        self.assertIn(":!atlantic", images["hosts"])
        self.assertEqual(images["serial"], 1)


if __name__ == "__main__":
    unittest.main()
