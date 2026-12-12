"""SC-7504: contract of the /edani-admins QA fixture user.

The reconciler qa-admin-fixture-user.sh owns EXACTLY ONE IdP fact — the human
test user qa-admin@e-dani.com of realm edani: it exists, is enabled, holds the
password of its 1Password item (vault k8s-pocharlies, item
keycloak-next-qa-admin, applied through the ExternalSecret
qa-admin-fixture-user-credentials) and is a member of /edani-admins — the only
group the ESCRITURA_CLUSTER guard of the panel accepts, at the edge (the
sso-chain JWT must carry it) and in the backend (DGX-1950: qa-con-rol gets 403
on POST /api/cron/run and /api/connectors/restart/{name} today; this fixture is
the account that must get 200, so the guard is provable in production). The
group is a realm fact the oauth2-proxy configs reference: this hook refuses to
create it.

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

SCRIPT = BASE / "scripts" / "qa-admin-fixture-user.sh"
JOB = BASE / "qa-admin-fixture-user-job.yaml"


class QaAdminFixtureContractTest(GroupFixtureContractMixin,
                                BootstrapSourceContractMixin,
                                unittest.TestCase):
    SCRIPT = SCRIPT
    JOB = JOB
    CM_NAME = "keycloak-qa-admin-fixture-user"
    ES_NAME = "qa-admin-fixture-user-credentials"
    ITEM = "keycloak-next-qa-admin"
    USERNAME = "qa-admin@e-dani.com"
    GROUP = "/edani-admins"
    FIRST_NAME = "QA"
    LAST_NAME = "Admin Fixture"
    # Named in the failure when the group is gone: no manifest mints it, the
    # oauth2-proxy allowed_groups list it.
    GROUP_OWNER_PHRASE = "owned by the realm itself"
    # A sentinel stands in for the real password: it must never surface in the
    # fake kcadm journal (argv), stdout or stderr.
    PASSWORD = "Sentinel-Password-4f8a2c-DoNotLog"
    EXTRA_LIBS = (FIXTURE_COMMON, GROUP_COMMON)

    def test_ci_checks_the_scripts_of_this_fixture(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        for script in ("qa-admin-fixture-user.sh", "group-fixture-user-common.sh"):
            self.assertIn("sh -n platform/keycloak-next/scripts/" + script, ci)
        self.assertIn("tests/test_qa_admin_fixture_user_contract.py", ci)


if __name__ == "__main__":
    unittest.main()
