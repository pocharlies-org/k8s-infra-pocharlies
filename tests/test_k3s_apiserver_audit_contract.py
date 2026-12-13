"""INFRA-1735: the k3s control-plane role must enable apiserver audit logging.

Contract (00-spec.md):
- C1: config.yaml.j2 renders with audit-policy-file, audit-log-path and the
  three rotation args; the policy ships in the repo and parses as a
  audit.k8s.io/v1 Policy at level Metadata.
- C4: the role creates the log dir (0700), writes the policy and verifies it
  is readable BEFORE writing the config with the args; no restart handler.
- C5: a disk preflight fails the run when the rotation ceiling (maxsize x
  maxbackup, plus margin) does not fit with headroom.
"""

import re
import unittest
from pathlib import Path

import yaml
from jinja2 import StrictUndefined, Template

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "ansible/roles/k3s_control_plane"
TEMPLATE = ROLE / "templates/config.yaml.j2"
POLICY = ROLE / "files/audit.yaml"
DEFAULTS = ROLE / "defaults/main.yml"
# The config surface lives in tasks/config.yml (SC-5907 split) so
# playbooks/apply-k3s-config.yml re-applies it on day 2.
TASKS = ROLE / "tasks/config.yml"
APPLY_PLAYBOOK = ROOT / "ansible/playbooks/apply-k3s-config.yml"

# Values the template consumes from group_vars/all.yml (kept in sync by hand:
# this test pins the audit surface, not the network layout).
GROUP_VARS = {
    "inventory_hostname": "ks5-cp-1",
    "k3s_first_server_ip": "100.107.21.89",
    "k3s_disable_components": ["traefik", "servicelb", "local-storage"],
    "k3s_tls_sans": ["k8s.lan.e-dani.com", "ks5-cp-1"],
    "k3s_cluster_cidr": "10.42.0.0/16",
    "k3s_service_cidr": "10.43.0.0/16",
    "tailscale_ipv4": "100.107.21.89",
    "k3s_flannel_iface": "tailscale0",
}


def render_config(host_vars=None, k3s_token="test-token"):
    defaults = yaml.safe_load(DEFAULTS.read_text())
    ctx = dict(GROUP_VARS)
    ctx.update(defaults)
    ctx.update(host_vars or {})
    tmpl = Template(
        TEMPLATE.read_text(), undefined=StrictUndefined
    )
    rendered = tmpl.render(lookup=lambda *a, **k: k3s_token, **ctx)
    return yaml.safe_load(rendered), defaults


def task_list():
    return yaml.safe_load(TASKS.read_text())


class K3sApiserverAuditContractTest(unittest.TestCase):
    def test_rendered_config_carries_the_five_audit_args(self):
        config, defaults = render_config()
        args = config.get("kube-apiserver-arg", [])
        expected = {
            f"audit-policy-file={defaults['k3s_audit_policy_path']}",
            f"audit-log-path={defaults['k3s_audit_log_path']}",
            f"audit-log-maxage={defaults['k3s_audit_log_maxage']}",
            f"audit-log-maxbackup={defaults['k3s_audit_log_maxbackup']}",
            f"audit-log-maxsize={defaults['k3s_audit_log_maxsize']}",
        }
        self.assertEqual(expected, set(args) & expected)
        # The k3s hardening guide fixes the destination: policy next to the
        # server dir, logs inside it, so a node without the dir cannot start
        # writing anywhere else.
        self.assertEqual(defaults["k3s_audit_policy_path"], "/var/lib/rancher/k3s/server/audit.yaml")
        self.assertEqual(defaults["k3s_audit_log_path"], "/var/lib/rancher/k3s/server/logs/audit.log")
        self.assertEqual(defaults["k3s_audit_log_dir"], "/var/lib/rancher/k3s/server/logs")

    def test_policy_parses_as_metadata_only(self):
        self.assertTrue(POLICY.exists(), "audit policy missing from the role")
        policy = yaml.safe_load(POLICY.read_text())
        self.assertEqual(policy["apiVersion"], "audit.k8s.io/v1")
        self.assertEqual(policy["kind"], "Policy")
        rules = policy["rules"]
        self.assertTrue(rules)
        # C6: Metadata for everything, no rule escalates the level.
        for rule in rules:
            self.assertEqual(rule["level"], "Metadata")

    def test_role_writes_policy_and_dir_before_config(self):
        names = [t.get("name", "") for t in task_list()]

        def index(pattern):
            hits = [i for i, n in enumerate(names) if re.search(pattern, n, re.I)]
            self.assertTrue(hits, f"no task matching {pattern!r} in {names}")
            return hits[0]

        dir_idx = index(r"audit.*dir")
        policy_idx = index(r"(write|copy).*audit polic")
        verify_idx = index(r"audit polic.*readable|readable.*audit polic")
        config_idx = index(r"Write k3s server config")
        preflight_idx = index(r"audit.*(disk|space)|space.*audit")
        self.assertLess(dir_idx, config_idx)
        self.assertLess(policy_idx, config_idx)
        self.assertLess(verify_idx, config_idx)
        self.assertLess(preflight_idx, config_idx)

    def test_audit_dir_is_created_mode_0700(self):
        for task in task_list():
            if re.search(r"audit.*dir", task.get("name", ""), re.I):
                module = [k for k in task if k.endswith("file") or k == "ansible.builtin.file"][0]
                self.assertEqual(task[module]["mode"], "0700")
                self.assertEqual(task[module]["state"], "directory")
                break
        else:
            self.fail("no task creates the audit log directory")

    def test_restart_is_rolling_never_two_servers_at_once(self):
        # C3/C4: the config write notifies the restart handler (SC-5907), so
        # the safety lives in the playbook: serial 1, handlers flushed before
        # the next control plane, and the node must be Ready again first.
        playbook = yaml.safe_load(APPLY_PLAYBOOK.read_text())
        play = playbook[0]
        self.assertEqual(play["serial"], 1)
        self.assertTrue(play.get("any_errors_fatal"))
        task_names = [t.get("name", "") for t in play["tasks"]]
        self.assertTrue(
            any("Restart k3s now" in n for n in task_names),
            "playbook must flush handlers before the next control plane",
        )
        self.assertTrue(
            any("Ready again" in n for n in task_names),
            "playbook must wait for the restarted node Ready before the next",
        )

    def test_disk_preflight_ceiling_math(self):
        _, defaults = render_config()
        maxsize = int(defaults["k3s_audit_log_maxsize"])
        maxbackup = int(defaults["k3s_audit_log_maxbackup"])
        margin = int(defaults["k3s_audit_disk_margin_mb"])
        # kube-logrotate keeps maxbackup old files PLUS the live one.
        ceiling_mb = maxsize * (maxbackup + 1)
        required = Template(defaults["k3s_audit_required_mb"], undefined=StrictUndefined).render(**defaults)
        self.assertEqual(int(required), ceiling_mb + margin)
        self.assertGreaterEqual(margin, 1024, "preflight margin must be at least 1 GiB")
        # The preflight must measure free space and fail on it.
        tasks = task_list()
        measurement = [t for t in tasks if re.search(r"audit.*(disk|space)|space.*audit", t.get("name", ""), re.I)]
        self.assertTrue(measurement)
        joined = yaml.safe_dump(measurement)
        self.assertIn("df", joined)
        self.assertIn("k3s_audit_required_mb", joined)
        # coreutils 9.x: "df: options -P and --output are mutually exclusive".
        cmd = next(t["ansible.builtin.command"] for t in measurement if "ansible.builtin.command" in t)
        self.assertNotRegex(cmd, r"(^|\s)-\w*P", cmd)

    def test_eviction_hard_default_and_ks5_cp_3_override(self):
        def eviction(config):
            return next(a for a in config["kubelet-arg"] if a.startswith("eviction-hard="))

        config, _ = render_config()
        self.assertEqual(
            "eviction-hard=nodefs.available<10%,imagefs.available<15%,memory.available<1Gi", eviction(config)
        )
        # ks5-cp-3 keeps the 5/5 it got leaving DiskPressure on 12-12.
        cp3 = yaml.safe_load((ROOT / "ansible/playbooks/host_vars/ks5-cp-3.yml").read_text())
        config, _ = render_config(cp3)
        self.assertEqual(
            "eviction-hard=nodefs.available<5%,imagefs.available<5%,memory.available<1Gi", eviction(config)
        )

    def test_token_renders_quoted_once_even_if_env_already_quoted(self):
        # ks5-cp-1 crash loop (13-12): K3S_TOKEN exported straight from a
        # node's config.yaml kept its quotes and rendered as token: ""K10…"".
        token = "K10abc123::server:deadbeef"
        for env in (token, f'"{token}"'):
            with self.subTest(env=env):
                config, _ = render_config(k3s_token=env)
                self.assertEqual(config["token"], token)


class K3sWorkerTokenTest(unittest.TestCase):
    # INFRA-1778: same fix as the control plane (INFRA-1735) on the worker template.
    def test_worker_token_renders_quoted_once_even_if_env_already_quoted(self):
        tmpl = Template(
            (ROOT / "ansible/roles/k3s_worker/templates/config.yaml.j2").read_text(),
            undefined=StrictUndefined,
        )
        token = "K10abc123::server:deadbeef"
        for env in (token, f'"{token}"'):
            with self.subTest(env=env):
                rendered = tmpl.render(
                    lookup=lambda *a, **k: env,
                    k3s_join_server_ip="100.107.21.89",
                    ansible_host="192.168.1.10",
                    k3s_flannel_iface="tailscale0",
                )
                self.assertEqual(yaml.safe_load(rendered)["token"], token)


if __name__ == "__main__":
    unittest.main()
