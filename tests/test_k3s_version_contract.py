"""INFRA-1674: every k3s node's version is declared in git and matches the cluster.

garagepi-almacen/oficina joined by hand with the installer's default version
(v1.37.2) while the control plane runs v1.36.2 — a kubelet newer than the
apiserver is unsupported (Kubernetes skew policy). The repo that governs the
k3s nodes is this one (ansible/), so the contract is:

  1. k3s_version in ansible/group_vars/all.yml equals the cluster's
     control-plane version — the version every node converges to;
  2. both Pi workers are declared in the ansible inventory (governed by the
     repo, not by hand);
  3. the alignment playbook re-installs the agent pinned to k3s_version and
     re-supplies the node args (the installer regenerates the unit from the
     args passed to it: omitted args are lost, docs.k3s.io/upgrades/manual).

When the control plane is upgraded, CLUSTER_K3S_VERSION and k3s_version move
together in the same PR.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
GROUP_VARS = (ROOT / "ansible/group_vars/all.yml").read_text(encoding="utf-8")
INVENTORY = ROOT / "ansible/inventory/ks5-tailscale.ini"
PLAYBOOK = ROOT / "ansible/playbooks/align-k3s-version.yml"

# Measured 2026-12-05 with:
#   kubectl get nodes -o custom-columns=NAME:.metadata.name,KUBELET:.status.nodeInfo.kubeletVersion
# (ks5-cp-1/2/3 and every other node: v1.36.2+k3s1).
CLUSTER_K3S_VERSION = "v1.36.2+k3s1"
PI_NODES = ("garagepi-almacen", "garagepi-oficina")


def declared_k3s_version() -> str:
    m = re.search(r'^k3s_version:\s*"([^"]+)"', GROUP_VARS, re.MULTILINE)
    assert m, "k3s_version not declared in ansible/group_vars/all.yml"
    return m.group(1)


def inventory() -> dict[str, dict[str, str]]:
    # Hand-rolled: ansible ini allows bare hostnames (no "="), which configparser rejects.
    sections: dict[str, dict[str, str]] = {}
    current = None
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            sections[current] = {}
        elif current is not None:
            host, _, rest = line.partition(" ")
            sections[current][host] = rest.strip()
    return sections


class K3sVersionContractTest(unittest.TestCase):
    def test_declared_version_matches_the_control_plane(self) -> None:
        self.assertEqual(
            declared_k3s_version(),
            CLUSTER_K3S_VERSION,
            "the k3s_version pin must equal the control-plane version: a node "
            "installed from this repo must not come out ahead of (or further "
            "than three minors behind) the apiserver",
        )

    def test_garage_workers_are_governed_by_the_inventory(self) -> None:
        cp = inventory()
        self.assertIn("garage_workers", cp, "garage_workers group missing")
        for node in PI_NODES:
            self.assertIn(node, cp["garage_workers"], f"{node} not in the inventory")
            self.assertTrue(
                cp["garage_workers"][node].startswith("ansible_host=100."),
                f"{node} must be reached over the tailnet",
            )

    def test_alignment_playbook_pins_the_version_and_keeps_node_args(self) -> None:
        self.assertTrue(PLAYBOOK.is_file(), "align-k3s-version.yml missing")
        text = PLAYBOOK.read_text(encoding="utf-8")
        self.assertIn('INSTALL_K3S_VERSION="{{ k3s_version }}"', text)
        # The installer regenerates the unit from the args passed to it: the
        # playbook must re-supply what the nodes were joined with.
        self.assertIn("--node-name", text)
        self.assertIn("--node-taint", text)
        self.assertIn("--flannel-iface", text)


if __name__ == "__main__":
    unittest.main()
