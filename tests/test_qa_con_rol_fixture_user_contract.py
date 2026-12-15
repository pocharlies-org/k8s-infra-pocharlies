"""INFRA-1736 C4 — the human fixture of the panel's mando.

One IdP fact and nothing else: qa-con-rol@e-dani.com exists in realm edani
(adopted from SC-479, never recreated), carries the password of its 1Password
item (keycloak-next-qa-con-rol, through the ExternalSecret of the job) and
belongs to /company-operator, the group routes_company_control.py demands on
every company-control write. Before this fixture, C4 could only be walked
through Dani's SSO — which is exactly why qa left it NO MEDIDO. The group is a
fact of the realm: the hook fails loud rather than minting it.

Functional and static proof come entirely from GroupFixtureContractMixin
(keycloak_hook_testlib.py), the shared body of the fixture family
(SKIRM-494, SC-7504). Asserted here is only what this fixture adds: that CI
really checks its scripts.
"""

import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # unittest from the repo root
from keycloak_hook_testlib import (BASE, FIXTURE_COMMON, GROUP_COMMON, ROOT,
                                   BootstrapSourceContractMixin,
                                   GroupFixtureContractMixin)

SCRIPT = BASE / "scripts" / "qa-con-rol-fixture-user.sh"
JOB = BASE / "qa-con-rol-fixture-user-job.yaml"


class QaConRolFixtureContractTest(GroupFixtureContractMixin,
                                 BootstrapSourceContractMixin,
                                 unittest.TestCase):
    SCRIPT = SCRIPT
    JOB = JOB
    CM_NAME = "keycloak-qa-con-rol-fixture-user"
    ES_NAME = "qa-con-rol-fixture-user-credentials"
    ITEM = "keycloak-next-qa-con-rol"
    USERNAME = "qa-con-rol@e-dani.com"
    GROUP = "/company-operator"
    FIRST_NAME = "QA"
    LAST_NAME = "Company Operator Fixture"
    # Named in the failure when the group is gone: no manifest mints it, the
    # panel company-control guard requires it.
    GROUP_OWNER_PHRASE = "owned by the realm itself"
    # A sentinel stands in for the real password: it must never surface in the
    # fake kcadm journal (argv), stdout or stderr.
    PASSWORD = "Sentinel-Password-9b3e7d-DoNotLog"
    EXTRA_LIBS = (FIXTURE_COMMON, GROUP_COMMON)

    def test_ci_checks_the_scripts_of_this_fixture(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        for script in ("qa-con-rol-fixture-user.sh", "group-fixture-user-common.sh"):
            self.assertIn("sh -n platform/keycloak-next/scripts/" + script, ci)
        self.assertIn("tests/test_qa_con_rol_fixture_user_contract.py", ci)


if __name__ == "__main__":
    unittest.main()
