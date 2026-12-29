"""DGX-2616: el Job que crea agentgateway-write:chat-navegador y lo concede a dos personas."""

import json
import re
import unittest

from keycloak_hook_testlib import BASE, build_fake_kcadm, run_hook

SCRIPT = BASE / "scripts" / "agentgateway-chat-navegador-grants.sh"
JOB = BASE / "agentgateway-chat-navegador-grants-job.yaml"
ROLE = "agentgateway-write:chat-navegador"

_GET = """\
        endpoint="$1"
        shift
        fields=""; prev=""
        for a in "$@"; do
          [ "$prev" = "--fields" ] && fields="$a"
          prev="$a"
        done
        case "$endpoint" in
          users/*/role-mappings/realm)
            uid="${endpoint#users/}"; uid="${uid%/role-mappings/realm}"
            if [ -f "$state/granted-$uid" ]; then cat "$state/granted-$uid"; else printf '\\n'; fi
            ;;
          users/*)
            uid="${endpoint#users/}"
            case "$fields" in
              id) printf '%s\\n' "$uid" ;;
              username)
                case "$uid" in
                  e51253a7-*) printf 'me@e-dani.com\\n' ;;
                  *) if [ -f "$state/qa-username" ]; then cat "$state/qa-username"; else printf 'qa-owu95@e-dani.com\\n'; fi ;;
                esac ;;
              enabled)
                case "$uid" in
                  e51253a7-*) printf 'true\\n' ;;
                  *) if [ -f "$state/qa-disabled" ]; then printf 'false\\n'; else printf 'true\\n'; fi ;;
                esac ;;
              serviceAccountClientId) printf '\\n' ;;
              *) exit 63 ;;
            esac
            ;;
          roles/*)
            [ -f "$state/role" ] || exit 1
            case "$fields" in
              composite) printf 'false\\n' ;;
              *) printf 'role-uuid\\n' ;;
            esac
            ;;
          *) exit 64 ;;
        esac
        exit 0
"""

_WRITES = """\
      create)
        [ "$1" = "roles" ] || exit 67
        touch "$state/role"
        exit 0
        ;;
      add-roles)
        uid=""; prev=""
        for a in "$@"; do
          [ "$prev" = "--uid" ] && uid="$a"
          prev="$a"
        done
        printf 'agentgateway-write:chat-navegador\\n' > "$state/granted-$uid"
        exit 0
        ;;
"""

FAKE = build_fake_kcadm("        exit 0\n", _GET, _WRITES)


def holders():
    raw = re.search(r'^HUMAN_GRANTEE_IDS="([^"]+)"', SCRIPT.read_text(), re.M).group(1)
    return dict(pair.split("=", 1) for pair in raw.split(","))


class ChatNavegadorGrantsTest(unittest.TestCase):
    def test_creates_the_role_and_grants_both_holders(self):
        result, journal, state = run_hook(SCRIPT, FAKE)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("create roles", journal)
        self.assertIn("composite=false", journal)
        for user_id in holders():
            self.assertIn(ROLE, state.get("granted-" + user_id, ""))

    def test_second_holder_mismatch_fails_the_job(self):
        for fixture in ({"qa-username": "otro@e-dani.com\n"}, {"qa-disabled": "1"}):
            result, _, _ = run_hook(SCRIPT, FAKE, fixtures=fixture)
            self.assertNotEqual(0, result.returncode, fixture)

    def test_everything_present_writes_nothing(self):
        fixtures = {"role": "1", **{"granted-" + u: ROLE + "\n" for u in holders()}}
        result, journal, _ = run_hook(SCRIPT, FAKE, fixtures=fixtures)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("create ", journal)
        self.assertNotIn("add-roles", journal)

    def test_holders_are_the_catalogued_grantees(self):
        roles = json.loads((BASE / "ROLES.yaml").read_text())["roles"]
        entry = next(r for r in roles if r["name"] == ROLE)
        self.assertEqual(sorted(entry["grantees"]), sorted(holders().values()))

    def test_job_runs_before_the_client_scope(self):
        def wave(path):
            return int(re.search(r'sync-wave: "(\d+)"', path.read_text()).group(1))

        self.assertLess(wave(JOB), wave(BASE / "agentgateway-chat-mcp-client.yaml"))


if __name__ == "__main__":
    unittest.main()
