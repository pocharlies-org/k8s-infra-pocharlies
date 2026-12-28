"""INFRA-2291: unused images expire after 24 h; atlantic restarts only on request."""
from pathlib import Path
import unittest

import yaml


ANSIBLE = Path(__file__).resolve().parents[1] / "ansible"


def load(path: str):
    return yaml.safe_load((ANSIBLE / path).read_text(encoding="utf-8"))


class NodeDiskCleanupContract(unittest.TestCase):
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
