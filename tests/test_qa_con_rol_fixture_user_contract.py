"""INFRA-1736 C4: contract of the /company-operator panel-mando fixture user.

The reconciler qa-con-rol-fixture-user.sh owns EXACTLY ONE IdP fact — the human
test user qa-con-rol@e-dani.com of realm edani (adopted from SC-479, never
recreated): it exists, is enabled, holds the password of its 1Password item
(vault k8s-pocharlies, item keycloak-next-qa-con-rol, applied through the
ExternalSecret qa-con-rol-fixture-user-credentials) and is a member of
/company-operator — the only group the company-control writes of the panel
accept (routes_company_control.py GRUPO_OPERADOR: without it, every mando is
403 not_company_operator). With it, "el panel sigue mandando" (C4) is provable
without Dani's SSO: a mando written with this identity must reach the
ConfigMap; one from an identity without the group must be denied. The group is
a realm fact the panel backend requires: this hook refuses to create it.

The functional and static proofs are the shared GroupFixtureContractMixin
(keycloak_hook_testlib.py), the same body SKIRM-494's fixture runs: both hooks
execute the identical shared flows. What is pinned here is only what this
fixture adds on top of them — that CI actually checks its scripts.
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
