"""SKIRM-494: contract of the Skirmbooks QA fixture user.

The reconciler skirmbooks-qa-fixture-user.sh owns EXACTLY ONE IdP fact — the
human test user qa@e-dani.com of realm edani: it exists, is enabled, holds the
password of its 1Password item (applied through the ExternalSecret
skirmbooks-qa-fixture-user-credentials) and is a member of /skirmbooks-users,
the only group oauth2-proxy-skirmbooks lets through (allowed_groups). The
group itself belongs to skirmbooks-sso.sh (wave 21): this hook refuses to
create it. The gestoria tenant role is NOT this hook's fact (migration 0096 of
skirmbooks-gestoria-src, applied: tenant skirmshop role owner).

The proofs live in GroupFixtureContractMixin (keycloak_hook_testlib.py): this
hook and qa-admin-fixture-user.sh (SC-7504) run the same shared flows, so they
share one body of tests rather than a copy — the same reason their hook bodies
were extracted to fixture-user-common.sh and group-fixture-user-common.sh.
"""

import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # unittest from the repo root
from keycloak_hook_testlib import (BASE, FIXTURE_COMMON, GROUP_COMMON,
                                   BootstrapSourceContractMixin,
                                   GroupFixtureContractMixin)

SCRIPT = BASE / "scripts" / "skirmbooks-qa-fixture-user.sh"
JOB = BASE / "skirmbooks-qa-fixture-user-job.yaml"


class SkirmbooksQaFixtureContractTest(GroupFixtureContractMixin,
                                      BootstrapSourceContractMixin,
                                      unittest.TestCase):
    SCRIPT = SCRIPT
    JOB = JOB
    CM_NAME = "keycloak-skirmbooks-qa-fixture-user"
    ES_NAME = "skirmbooks-qa-fixture-user-credentials"
    ITEM = "keycloak-next-qa"
    USERNAME = "qa@e-dani.com"
    GROUP = "/skirmbooks-users"
    FIRST_NAME = "QA"
    LAST_NAME = "Fixture"
    # Named in the failure when the group is gone: the wave-21 owner.
    GROUP_OWNER_PHRASE = "owned by skirmbooks-sso.sh"
    # A sentinel stands in for the real password: it must never surface in the
    # fake kcadm journal (argv), stdout or stderr.
    PASSWORD = "Sentinel-Password-9c1d7b-DoNotLog"
    EXTRA_LIBS = (FIXTURE_COMMON, GROUP_COMMON)


if __name__ == "__main__":
    unittest.main()
