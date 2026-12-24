"""Contract of the INFRA-1984 hook: the edani Google button creates no users."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # unittest from the repo root
from keycloak_hook_testlib import BANNED_EXTERNS, BASE, COMMON, hook_code

SCRIPT = BASE / "scripts" / "google-broker-link-only.sh"
FLOW = "first broker login auto-link"
CREATE = "idp-create-user-if-unique"
DETECT = "idp-detect-existing-broker-user"
LINK = "idp-auto-link"
REVIEW = "idp-review-profile"

FAKE_KCADM = """#!/usr/bin/env python3
import json, os, sys

path = os.environ["FAKE_STATE"]
state = json.load(open(path))
verb, url, *args = sys.argv[1:]
opt = lambda name: args[args.index(name) + 1] if name in args else None
if verb == "get" and url == "identity-provider/instances/google":
    if "--fields" in args:
        print(state["idp_flow"])
    else:
        print(json.dumps({"config": state["idp_config"]}, indent=2))
elif verb == "update" and url == "identity-provider/instances/google":
    for i, arg in enumerate(args):
        if arg == "-s":
            key, value = args[i + 1].split("=", 1)
            state["idp_config"][key.removeprefix("config.")] = value
    state["writes"].append("idp")
elif verb == "get" and url.endswith("/executions"):
    for row in sorted(state["executions"], key=lambda r: r["priority"]):
        print(",".join(str(row.get(f, "")) for f in opt("--fields").split(",")))
elif verb == "create" and url.endswith("/executions/execution"):
    body = json.loads(opt("-b"))
    state["executions"].append({"id": "new", "providerId": body["provider"],
                                "requirement": "DISABLED", "priority": body["priority"]})
    state["writes"].append("add " + body["provider"])
elif verb == "update" and url.endswith("/executions"):
    body = json.loads(opt("-b"))
    row = next(r for r in state["executions"] if r["id"] == body["id"])
    row.update(requirement=body["requirement"], priority=body["priority"])
    state["writes"].append(row["providerId"] + " " + body["requirement"])
elif verb == "delete":
    state["executions"] = [r for r in state["executions"] if r["id"] != url.rsplit("/", 1)[1]]
    state["writes"].append("delete")
elif verb == "update":
    for i, arg in enumerate(args):
        if arg == "-s":
            key, value = args[i + 1].split("=", 1)
            state["settings"][key] = value
json.dump(state, open(path, "w"))
"""


def live_state():
    """The flow as read from the live realm on 24-12-2026 (the parts it owns)."""
    return {
        "idp_flow": FLOW,
        "idp_config": {"syncMode": "IMPORT"},
        "executions": [
            {"id": "r", "providerId": REVIEW, "requirement": "REQUIRED", "priority": -1},
            {"id": "c", "providerId": CREATE, "requirement": "ALTERNATIVE", "priority": 0},
            {"id": "l", "providerId": LINK, "requirement": "ALTERNATIVE", "priority": 10},
        ],
        "settings": {},
        "writes": [],
    }


def run(state, mode="ensure"):
    with tempfile.TemporaryDirectory() as tmp:
        fake = pathlib.Path(tmp) / "kcadm"
        fake.write_text(FAKE_KCADM)
        fake.chmod(0o755)
        store = pathlib.Path(tmp) / "state.json"
        store.write_text(json.dumps(state))
        env = dict(os.environ, MODE=mode, KCADM=str(fake), FAKE_STATE=str(store),
                   KC_BOOTSTRAP_ADMIN_USERNAME="admin", KC_BOOTSTRAP_ADMIN_PASSWORD="x")
        result = subprocess.run(["/bin/sh", str(SCRIPT)], capture_output=True, text=True, env=env)
        return result, json.loads(store.read_text())


def requirements(state):
    return {r["providerId"]: r["requirement"] for r in state["executions"]}


class GoogleBrokerLinkOnlyTest(unittest.TestCase):
    def test_ensure_stops_creating_users_and_keeps_thirty_days(self):
        result, state = run(live_state())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(requirements(state), {REVIEW: "DISABLED", CREATE: "DISABLED", DETECT: "REQUIRED", LINK: "REQUIRED"})
        self.assertEqual(state["idp_config"], {"syncMode": "IMPORT", "filteredByClaim": "true",
                                               "claimFilterName": "email_verified", "claimFilterValue": "true"})
        # The editable form closes first; then detect, before anything can create users.
        self.assertEqual(state["writes"][:4], [REVIEW + " DISABLED", "idp", "add " + DETECT, DETECT + " REQUIRED"])
        self.assertEqual(state["settings"]["eventsEnabled"], "true")
        self.assertEqual(state["settings"]["eventsExpiration"], "2592000")
        self.assertEqual(state["settings"]["attributes.adminEventsExpiration"], "2592000")
        for event in ("REGISTER", "LOGIN", "IDENTITY_PROVIDER_FIRST_LOGIN_ERROR"):
            self.assertIn(f'"{event}"', state["settings"]["enabledEventTypes"])

    def test_second_run_writes_nothing_to_the_flow(self):
        _, state = run(live_state())
        state["writes"] = []
        result, state = run(state)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(state["writes"], ["idp"])  # same values again, nothing on the flow

    def test_rollback_restores_the_read_flow(self):
        _, state = run(live_state())
        result, state = run(state, mode="rollback")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = live_state()["executions"]
        expected[0]["requirement"] = "DISABLED"  # the takeover form never comes back
        self.assertEqual(state["executions"], expected)
        self.assertEqual(state["settings"]["eventsEnabled"], "false")
        self.assertEqual(state["idp_config"]["filteredByClaim"], "false")

    def test_fails_closed_without_writing_when_the_idp_uses_another_flow(self):
        state = live_state()
        state["idp_flow"] = "first broker login"
        result, state = run(state)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((state["writes"], state["settings"]), ([], {}))

    def test_only_image_safe_externals(self):
        code = hook_code(SCRIPT, COMMON)
        for banned in BANNED_EXTERNS:
            self.assertNotIn(banned, code)


if __name__ == "__main__":
    unittest.main()
