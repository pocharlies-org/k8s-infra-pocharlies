"""INFRA-1741: contract of the agent-jake browser identity (SC-7760 finding).

The reconciler agent-jake-user.sh owns EXACTLY ONE IdP fact — the human user
agent-jake@e-dani.com of realm edani: it exists, is enabled, holds the
password of its 1Password item (vault k8s-pocharlies, item
keycloak-next-agent-jake, applied through the ExternalSecret
agent-jake-user-credentials) and belongs to /dashboard-viewers and NOT to
/company-operator. The shared Chrome of the agents on dgx.e-dani.com signed in
as me@e-dani.com (puede_operar true, measured 11-12-2026): this principal is
the read-only identity that replaces it — oauth2-proxy admits
/dashboard-viewers to the panel and the write guards refuse it. Neither group
is created here: both are realm facts the oauth2-proxy allowed_groups and the
panel's GRUPO_OPERADOR reference, and the hook fails loud if the granted one
is gone.

The functional and static proofs are the shared GroupFixtureContractMixin
(keycloak_hook_testlib.py) — the same body the qa fixtures run, plus the
forbidden-group half this fixture uses. What is pinned here is what this hook
adds on top of them: the denied-group pin, and that CI checks its scripts.
"""

import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # unittest from the repo root
from keycloak_hook_testlib import (BASE, FIXTURE_COMMON, GROUP_COMMON, ROOT,
                                   BootstrapSourceContractMixin,
                                   GroupFixtureContractMixin)

SCRIPT = BASE / "scripts" / "agent-jake-user.sh"
JOB = BASE / "agent-jake-user-job.yaml"


class AgentJakeUserContractTest(GroupFixtureContractMixin,
                                BootstrapSourceContractMixin,
                                unittest.TestCase):
    SCRIPT = SCRIPT
    JOB = JOB
    CM_NAME = "keycloak-agent-jake-user"
    ES_NAME = "agent-jake-user-credentials"
    ITEM = "keycloak-next-agent-jake"
    USERNAME = "agent-jake@e-dani.com"
    GROUP = "/dashboard-viewers"
    # The panel's write group (dgx-infra identidad_panel.py, GRUPO_OPERADOR):
    # ensure removes the user from it, rollback never re-adds it.
    FORBIDDEN_GROUP = "/company-operator"
    FIRST_NAME = "Agent"
    LAST_NAME = "Jake"
    # Named in the failure when the group is gone: no manifest mints it, the
    # oauth2-proxy allowed_groups list it.
    GROUP_OWNER_PHRASE = "owned by the realm itself"
    # A sentinel stands in for the real password: it must never surface in the
    # fake kcadm journal (argv), stdout or stderr.
    PASSWORD = "Sentinel-Password-9d3e7b-DoNotLog"
    EXTRA_LIBS = (FIXTURE_COMMON, GROUP_COMMON)

    def test_script_pins_the_denied_group(self):
        # The deny half of the library is guarded by a pin the environment
        # cannot move, exactly like the granted group.
        code = self.SCRIPT.read_text()
        self.assertIn('FORBIDDEN_GROUP_PIN="/company-operator"', code)

    def test_ci_checks_the_scripts_of_this_identity(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        self.assertIn("sh -n platform/keycloak-next/scripts/agent-jake-user.sh", ci)
        self.assertIn("tests/test_agent_jake_user_contract.py", ci)


if __name__ == "__main__":
    unittest.main()
