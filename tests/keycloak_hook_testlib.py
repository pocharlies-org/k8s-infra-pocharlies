"""Shared harness for the platform/keycloak-next PostSync hook contract tests.

Owned by OWU-28-g (the hooks' bootstrap was extracted to
platform/keycloak-next/scripts/kc-admin-common.sh; the test-side equivalent
lives here): the fake-kcadm skeleton, the reconciler runner and the small
helpers every hook contract test needs. Used by
test_agentgateway_write_grant_daniel_contract.py,
test_agentgateway_write_fixture_user_contract.py and
test_keycloak_agentgateway_role_contract.py.
"""

import base64
import json
import os
import pathlib
import subprocess
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "platform" / "keycloak-next"
COMMON = BASE / "scripts" / "kc-admin-common.sh"
# Shared fixture-user machinery (SKIRM-494): sourced by both fixture hooks.
FIXTURE_COMMON = BASE / "scripts" / "fixture-user-common.sh"
# Shared group-membership machinery (SC-7504): sourced by the two group fixtures.
GROUP_COMMON = BASE / "scripts" / "group-fixture-user-common.sh"

# The reconcilers run inside the pinned Keycloak image, which ships no awk
# (SC-1215). Only these externals may be invoked.
IMAGE_SAFE_EXTERNS = ("kcadm", "sed", "grep", "tr", "wc", "rm", "sleep")

# Identity constants shared by the write-grant contract tests (pinned values,
# never environment-switchable — the hooks themselves pin them too).
SUBJECT = "e51253a7-c137-4c6c-9fb9-af9cecd3b147"  # Daniel's immutable user id
FIXTURE = "qa-write-sin-vinculo@e-dani.com"  # OWU-28-g reverse C2 fixture
ROLE = "agentgateway-write"
SA = "service-account-agentgateway-mcp"

# The Keycloak 26.6.2 image ships no awk/jq/python (SC-1215).
BANNED_EXTERNS = ("awk", "jq ", "jq\n", "python3", "curl", "base64")


def code_lines(script_text):
    """Executable lines only (comments dropped): the comments name the very
    binaries and flags the contract forbids, to explain why."""
    return "\n".join(
        line for line in script_text.splitlines() if not lstrip_comment(line)
    )


def lstrip_comment(line):
    return line.lstrip().startswith("#")


def hook_code(*paths):
    """Executable lines of a hook script plus the shared bootstrap it sources."""
    return code_lines("".join(pathlib.Path(p).read_text() for p in paths))


def make_token(roles, azp):
    claims = json.dumps(
        {"azp": azp, "aud": "mcp.lan.e-dani.com", "realm_access": {"roles": roles}},
        separators=(",", ":"),
    )
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    payload = base64.urlsafe_b64encode(claims.encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


def run_hook(script, fake_kcadm, *, mode="ensure", fixtures=None, flags=None,
             extra_env=None):
    """Drive a real reconciler script against a fake kcadm.

    fixtures: dict of state-file name -> content. flags: state-file names
    touched with "1" (the boolean fixtures). Returns (result, journal,
    state_files).
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        state = tmp_path / "state"
        state.mkdir()
        journal = tmp_path / "journal"
        journal.touch()
        fake = tmp_path / "kcadm.sh"
        fake.write_text(fake_kcadm)
        fake.chmod(0o755)
        for name, content in (fixtures or {}).items():
            (state / name).write_text(content)
        for name in flags or ():
            (state / name).write_text("1")
        env = os.environ.copy()
        env.update(
            {
                "MODE": mode,
                "KCADM": str(fake),
                "KC_BOOTSTRAP_ADMIN_USERNAME": "test-admin",
                "KC_BOOTSTRAP_ADMIN_PASSWORD": "not-a-real-secret",
                "KEYCLOAK_URL": "http://keycloak.stub.invalid",
                "FAKE_STATE": str(state),
                "FAKE_JOURNAL": str(journal),
            }
        )
        env.update(extra_env or {})
        result = subprocess.run(
            ["/bin/sh", str(script)], capture_output=True, text=True, env=env
        )
        state_files = {p.name: p.read_text() for p in sorted(state.iterdir())}
        return result, journal.read_text(), state_files


# ---------------------------------------------------------------------------
# Fake kcadm assembly. The hooks' fakes share the journal preamble and the
# add-roles/remove-roles block; only the get dispatch and the extra commands
# differ per hook.

_PREAMBLE = """\
#!/bin/sh
command="$1"
shift
state="$FAKE_STATE"
journal="$FAKE_JOURNAL"
printf '%s %s\\n' "$command" "$*" >>"$journal"
"""


def add_remove_roles_case(uid_guard):
    """The add-roles/remove-roles case shared by the grant hooks: the write is
    journaled, guarded by uid, and honours the addroles-fail /
    addroles-silent-noop state fixtures (SC-1215: a 0-exit write that did not
    land must be caught by the post-ensure read)."""
    return f"""\
      add-roles|remove-roles)
        uid=""; rolename=""; prev=""
        for a in "$@"; do
          [ "$prev" = "--uid" ] && uid="$a"
          [ "$prev" = "--rolename" ] && rolename="$a"
          prev="$a"
        done
        [ "$uid" = {uid_guard} ] || exit 65
        if [ "$command" = add-roles ]; then
          if [ -f "$state/addroles-fail" ]; then
            printf 'HTTP/1.1 400 Bad Request\\n'
            printf 'Error: unknown role %s\\n' "$rolename"
            exit 1
          fi
          if [ ! -f "$state/addroles-silent-noop" ]; then
            touch "$state/user-roles"
            printf '%s\\n' "$rolename" >> "$state/user-roles"
          fi
        else
          if [ -f "$state/user-roles" ]; then
            grep -Fxv "$rolename" "$state/user-roles" > "$state/user-roles.tmp" || true
            mv "$state/user-roles.tmp" "$state/user-roles"
          fi
        fi
        exit 0
        ;;
"""


def build_fake_kcadm(config_body, get_body, write_cases, tail="", fns=""):
    return (
        _PREAMBLE
        + (fns or "")
        + "\ncase \"$command\" in\n"
        + "  config)\n" + config_body + "    ;;\n"
        + "  get)\n" + get_body + "    ;;\n"
        + write_cases
        + (tail or "  *)\n    exit 66\n    ;;\n")
        + "esac\n"
    )


class BootstrapSourceContractMixin:
    """The hook must source kc-admin-common.sh (no local bootstrap copy) and,
    together with it, only invoke externals the pinned Keycloak image ships
    (SC-1215). Mixed into the hook static tests, which provide SCRIPT."""

    def test_script_sources_the_shared_bootstrap(self):
        script = self.SCRIPT.read_text()
        self.assertIn('. "${0%/*}/kc-admin-common.sh"', script)
        self.assertNotIn("login_admin() {", script)
        self.assertIn('KCADM_TMP_FILES="${KCADM_OUT}"', script)

    # Hook-specific shared libraries the hook sources in addition to
    # kc-admin-common.sh (e.g. fixture-user-common.sh, SKIRM-494): mixed into
    # the same image-safe audit.
    EXTRA_LIBS = ()

    def test_script_only_invokes_image_safe_externals(self):
        # The Keycloak 26.6.2 image ships no awk/jq/python (SC-1215). The
        # shared bootstrap runs in the same image, so it is audited too.
        code = hook_code(self.SCRIPT, COMMON, *self.EXTRA_LIBS)
        for banned in BANNED_EXTERNS:
            self.assertNotIn(banned, code, f"{banned} is not available in the pinned image")


def assert_job_hardened(test, manifest):
    """The PostSync Job shape every write-grant hook shares: PostSync wave 25,
    non-root, tokenless, pinned image, bootstrap env."""
    test.assertIn("argocd.argoproj.io/hook: PostSync", manifest)
    test.assertIn('argocd.argoproj.io/sync-wave: "25"', manifest)
    test.assertIn("activeDeadlineSeconds: 900", manifest)
    test.assertIn("automountServiceAccountToken: false", manifest)
    test.assertIn("runAsNonRoot: true", manifest)
    test.assertIn("readOnlyRootFilesystem: true", manifest)
    test.assertIn("quay.io/keycloak/keycloak:26.6.2@sha256:", manifest)
    test.assertIn("name: keycloak-bootstrap", manifest)
    test.assertIn("value: edani", manifest)


class SilentWriteContractMixin:
    """SC-1215: kcadm can swallow server answers. A write that fails must
    surface the server reply, and a 0-exit write that did not land must be
    caught by the post-ensure read, not reported as granted. Mixed into the
    write-grant functional tests, which provide run_reconciler(mode,
    fixtures=...) and may override NOOP_FIXTURES."""

    ROLE = "agentgateway-write"
    NOOP_FIXTURES = {"addroles-silent-noop": "1"}

    def test_ensure_surfaces_server_reply_on_write_failure(self):
        result, _, _ = self.run_reconciler("ensure", fixtures={"addroles-fail": "1"})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("server replied", result.stderr)

    def test_ensure_post_assertion_fails_when_the_write_silently_noops(self):
        result, _, state = self.run_reconciler("ensure", fixtures=self.NOOP_FIXTURES)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("post-ensure assertion failed", result.stderr)
        self.assertNotIn(self.ROLE, state.get("user-roles", ""))


# The get dispatch tail shared by the grant-hook fakes: the role lookup
# (missing = fail closed) and the unknown-endpoint trap.
_GET_TAIL = """\
          roles/*)
            if [ -f "$state/role-missing" ]; then exit 1; fi
            printf 'role-uuid\\n'
            ;;
          *)
            exit 64
            ;;
        esac
        exit 0
"""

# --- grant-daniel (OWU-80): the pinned human's direct realm-role mapping ----

_DANIEL_GET = """\
        endpoint="$1"
        shift
        fields=""
        prev=""
        for a in "$@"; do
          [ "$prev" = "--fields" ] && fields="$a"
          prev="$a"
        done
        case "$endpoint" in
          users/*/role-mappings/realm)
            if [ -f "$state/user-roles" ]; then cat "$state/user-roles"; else printf '\\n'; fi
            ;;
          users/*)
            if [ -f "$state/user-missing" ]; then exit 1; fi
            case "$fields" in
              id) printf '%s\\n' "${endpoint#users/}" ;;
              username) if [ -f "$state/user-username" ]; then cat "$state/user-username"; else printf 'me@e-dani.com\\n'; fi ;;
              enabled) if [ -f "$state/user-enabled" ]; then cat "$state/user-enabled"; else printf 'true\\n'; fi ;;
              serviceAccountClientId) if [ -f "$state/user-sa" ]; then cat "$state/user-sa"; else printf '\\n'; fi ;;
              *) exit 63 ;;
            esac
            ;;
""" + _GET_TAIL

DANIEL_FAKE_KCADM = build_fake_kcadm(
    "        exit 0\n",
    _DANIEL_GET,
    add_remove_roles_case('"$FAKE_SUBJECT"'),
)


# --- fixture user (OWU-28-g + SKIRM-494): creates the user, re-applies the
# password. The two fixture hooks (agentgateway-write-fixture-user.sh and
# skirmbooks-qa-fixture-user.sh) share this dispatch: they differ only in the
# grant endpoints (realm-role mappings vs the groups list), and the update
# body is emitted once as a fake function (the CI duplicados guard forbids
# copying it into a second fake).

_FIXTURE_GET_HEAD = """\
        endpoint="$1"
        shift
        fields=""
        exact=""
        prev=""
        for a in "$@"; do
          [ "$prev" = "--fields" ] && fields="$a"
          case "$a" in username=*) exact="yes";; esac
          prev="$a"
        done
        case "$endpoint" in
          users)
            # exact-username resolution (the fixture id is minted, not pinned)
            if [ -n "$exact" ]; then
              if [ -f "$state/two-users" ]; then printf 'id-one\\nid-two\\n'; exit 0; fi
              if [ -f "$state/user-exists" ]; then printf 'fixture-user-id\\n'; fi
              exit 0
            fi
            exit 64
            ;;
"""

_FIXTURE_ROLE_MAPPINGS_CASE = """\
          users/*/role-mappings/realm)
            if [ -f "$state/user-roles" ]; then cat "$state/user-roles"; fi
            ;;
"""

# SKIRM-494: the group list of the skirmbooks fixture — the group is resolved
# by exact path from `groups --fields id,path`, and membership is read from
# user-groups (the same state file the OWU-28-g fake uses for "no groups").
_SKIRMBOOKS_GROUPS_CASE = """\
          groups)
            if [ -f "$state/group-missing" ]; then exit 0; fi
            printf 'skirmbooks-users-gid,%s\\n' "$FAKE_GROUP"
            # INFRA-1741: hooks that deny a group resolve its id from the same
            # list; the line appears only when FAKE_FORBIDDEN_GROUP is set.
            if [ -n "${FAKE_FORBIDDEN_GROUP:-}" ]; then
              printf 'operator-gid,%s\\n' "$FAKE_FORBIDDEN_GROUP"
            fi
            ;;
"""

_FIXTURE_USER_GROUPS_CASE = """\
          users/*/groups)
            if [ -f "$state/user-groups" ]; then cat "$state/user-groups"; fi
            ;;
"""

_FIXTURE_USER_FIELDS_CASE = """\
          users/*)
            case "$fields" in
              id) printf '%s\\n' "${endpoint#users/}" ;;
              username) printf '%s\\n' "$FAKE_USERNAME" ;;
              enabled)
                if [ -f "$state/user-disabled" ]; then printf 'false\\n'
                else printf 'true\\n'; fi ;;
              serviceAccountClientId)
                if [ -f "$state/user-sa" ]; then printf 'some-client\\n'
                else printf '\\n'; fi ;;
              firstName)
                if [ -f "$state/user-firstname" ]; then cat "$state/user-firstname"
                else printf '\\n'; fi ;;
              lastName)
                if [ -f "$state/user-lastname" ]; then cat "$state/user-lastname"
                else printf '\\n'; fi ;;
              *) exit 63 ;;
            esac
            ;;
"""

_FIXTURE_GET = (_FIXTURE_GET_HEAD + _FIXTURE_ROLE_MAPPINGS_CASE
                + _FIXTURE_USER_GROUPS_CASE + _FIXTURE_USER_FIELDS_CASE
                + _GET_TAIL)

_SKIRMBOOKS_GET = (_FIXTURE_GET_HEAD + _SKIRMBOOKS_GROUPS_CASE
                   + _FIXTURE_USER_GROUPS_CASE + _FIXTURE_USER_FIELDS_CASE
                   + _GET_TAIL)

# Emitted once per fake (duplicados guard): both update cases call it.
_UPDATE_USER_FIELDS_FN = """\
update_user_fields() {
  # profile-silent-noop: the server answers 0 and writes nothing, so the
  # post-update read must catch it (SC-1215).
  for a in "$@"; do
    case "$a" in
      enabled=true) rm -f "$state/user-disabled" ;;
      enabled=false) touch "$state/user-disabled" ;;
      firstName=*)
        [ -f "$state/profile-silent-noop" ] || printf '%s\\n' "${a#firstName=}" > "$state/user-firstname" ;;
      lastName=*)
        [ -f "$state/profile-silent-noop" ] || printf '%s\\n' "${a#lastName=}" > "$state/user-lastname" ;;
    esac
  done
}
"""

_FIXTURE_CREATE_CASE = """\
      create)
        # create users …: the fixture hooks are the ONLY reconcilers of this
        # platform that create users.
        if [ "$1" != "users" ]; then exit 67; fi
        if [ -f "$state/create-fail" ]; then
          printf 'HTTP/1.1 400 Bad Request\\n'
          printf 'Error: User exists with same username\\n'
          exit 1
        fi
        touch "$state/user-exists"
        for a in "$@"; do
          case "$a" in
            firstName=*) printf '%s\\n' "${a#firstName=}" > "$state/user-firstname" ;;
            lastName=*) printf '%s\\n' "${a#lastName=}" > "$state/user-lastname" ;;
          esac
        done
        exit 0
        ;;
"""

_FIXTURE_SET_PASSWORD_CASE = """\
      set-password)
        # The password must arrive ONLY as the KC_CLI_PASSWORD environment
        # (kcadm 26's default for --new-password): an argv leak or a missing
        # environment fails here, loudly.
        for a in "$@"; do
          case "$a" in --new-password*|*"$FAKE_PASSWORD"*) exit 70 ;; esac
        done
        if [ -z "${KC_CLI_PASSWORD:-}" ]; then exit 71; fi
        if [ "${KC_CLI_PASSWORD:-}" != "$FAKE_PASSWORD" ]; then exit 72; fi
        touch "$state/password-applied"
        exit 0
        ;;
"""

_FIXTURE_UPDATE_CASE = """\
      update)
        update_user_fields "$@"
        exit 0
        ;;
"""

# SKIRM-494: the same update plus the membership endpoint (PUT and DELETE on
# users/<id>/groups/<gid>), guarded by membership-fail / membership-silent-noop.
_SKIRMBOOKS_UPDATE_CASE = """\
      update)
        endpoint="$1"
        shift
        case "$endpoint" in
          users/*/groups/*)
            if [ -f "$state/membership-fail" ]; then
              printf 'HTTP/1.1 404 Not Found\\n'
              printf 'Error: group not found\\n'
              exit 1
            fi
            [ -f "$state/membership-silent-noop" ] || printf '%s\\n' "$FAKE_GROUP" >> "$state/user-groups"
            exit 0
            ;;
          users/*) update_user_fields "$@"; exit 0 ;;
          *) exit 68 ;;
        esac
        ;;
      delete)
        endpoint="$1"
        case "$endpoint" in
          users/*/groups/*)
            # INFRA-1741: the same DELETE serves the denied-group removal; the
            # gid picks which path leaves user-groups, and the forbidden-*
            # fixtures fail the removal the way membership-* fail the grant.
            name="$FAKE_GROUP"
            [ "${endpoint##*/}" = "operator-gid" ] && name="$FAKE_FORBIDDEN_GROUP"
            if [ "$name" = "$FAKE_FORBIDDEN_GROUP" ]; then
              if [ -f "$state/forbidden-removal-fail" ]; then
                printf 'HTTP/1.1 500 Internal Server Error\\n'
                printf 'Error: removal refused\\n'
                exit 1
              fi
              if [ -f "$state/forbidden-removal-silent-noop" ]; then exit 0; fi
            fi
            if [ -f "$state/user-groups" ]; then
              grep -Fxv "$name" "$state/user-groups" > "$state/user-groups.tmp" || true
              mv "$state/user-groups.tmp" "$state/user-groups"
            fi
            ;;
          *) exit 69 ;;
        esac
        exit 0
        ;;
"""

_FIXTURE_WRITE_CASES = (_FIXTURE_CREATE_CASE + _FIXTURE_SET_PASSWORD_CASE
                        + _FIXTURE_UPDATE_CASE
                        + add_remove_roles_case('"fixture-user-id"'))

FIXTURE_FAKE_KCADM = build_fake_kcadm("        exit 0\n", _FIXTURE_GET,
                                      _FIXTURE_WRITE_CASES,
                                      fns=_UPDATE_USER_FIELDS_FN)

# SKIRM-494 (skirmbooks-qa-fixture-user.sh): same fixture machinery, the
# grant is the /skirmbooks-users membership instead of a realm role.
SKIRMBOOKS_QA_FAKE_KCADM = build_fake_kcadm(
    "        exit 0\n", _SKIRMBOOKS_GET,
    _FIXTURE_CREATE_CASE + _FIXTURE_SET_PASSWORD_CASE + _SKIRMBOOKS_UPDATE_CASE,
    fns=_UPDATE_USER_FIELDS_FN)


# --- write-role (SC-44 + OWU-80 + OWU-28-g): the exclusivity auditor ---------

_WRITE_ROLE_GET = """\
        res="$1"
        shift
        fields=""; q=""; exact=""
        prev=""
        for a in "$@"; do
          [ "$prev" = "--fields" ] && fields="$a"
          case "$a" in clientId=*) q="${a#clientId=}";; max=*) q="list";; username=*) exact="yes";; esac
          prev="$a"
        done
        case "$res" in
          clients)
            if [ "$q" = "agentgateway-mcp" ]; then printf 'mcp-uuid\\n'; exit 0; fi
            if [ "$fields" = "id,clientId,serviceAccountsEnabled" ]; then
              printf 'mcp-uuid,agentgateway-mcp,true\\nchat-uuid,chat-agentgateway,true\\n'
              exit 0
            fi
            exit 61
            ;;
          clients/*/service-account-user)
            case "$res" in
              clients/mcp-uuid/service-account-user)
                case "$fields" in
                  id) printf 'sa-mcp\\n' ;;
                  username) printf 'service-account-agentgateway-mcp\\n' ;;
                esac ;;
              clients/chat-uuid/service-account-user)
                case "$fields" in
                  id) printf 'sa-chat\\n' ;;
                  username) printf 'service-account-chat-agentgateway\\n' ;;
                esac ;;
            esac
            exit 0
            ;;
          clients/*/client-secret)
            printf 'not-a-real-secret\\n'
            ;;
          clients/mcp-uuid)
            case "$fields" in
              enabled|serviceAccountsEnabled) printf 'true\\n' ;;
              *) printf '\\n' ;;
            esac
            ;;
          roles/*/users)
            printf 'service-account-agentgateway-mcp\\n'
            if fx intruder; then
              printf 'intruder@e-dani.com\\n'
            elif fx fixture_present; then
              printf 'qa-write-sin-vinculo@e-dani.com\\n'
            elif ! fx human_absent; then
              printf 'me@e-dani.com\\n'
            fi
            ;;
          roles/*/groups)
            printf ''
            ;;
          roles/agentgateway-write)
            case "$fields" in
              composite) printf 'false\\n' ;;
              *) printf 'role-uuid\\n' ;;
            esac
            ;;
          users)
            if [ -n "$exact" ]; then
              # exact-username search of the OWU-28-g fixture tolerance
              if fx fixture_present; then printf 'fixture-id\\n'; fi
              exit 0
            fi
            if fx human_absent; then printf 'other-id\\n'
            elif fx intruder; then printf "$FAKE_SUBJECT\\nintruder-id\\nother-id\\n"
            else printf "$FAKE_SUBJECT\\nother-id\\n"; fi
            if fx fixture_present; then printf 'fixture-id\\n'; fi
            ;;
          users/*/role-mappings/realm/composite)
            uid="${res#users/}"; uid="${uid%/role-mappings/realm/composite}"
            case "$uid" in
              sa-mcp) printf 'agentgateway-write\\ndefault-roles-edani\\n' ;;
              sa-chat) printf 'default-roles-edani\\n' ;;
              "$FAKE_SUBJECT")
                if fx human_absent; then printf 'default-roles-edani\\n'
                else printf 'agentgateway-write\\ndefault-roles-edani\\n'; fi ;;
              fixture-id)
                if fx fixture_present; then printf 'agentgateway-write\\ndefault-roles-edani\\n'
                else printf 'default-roles-edani\\n'; fi ;;
              intruder-id) printf 'agentgateway-write\\n' ;;
              *) printf 'default-roles-edani\\n' ;;
            esac
            ;;
          users/*/role-mappings/realm)
            uid="${res#users/}"; uid="${uid%/role-mappings/realm}"
            case "$uid" in
              sa-mcp) printf 'agentgateway-write\\n' ;;
              "$FAKE_SUBJECT")
                if fx human_absent || fx intruder; then printf 'default-roles-edani\\n'
                else printf 'agentgateway-write\\ndefault-roles-edani\\n'; fi ;;
              fixture-id)
                if fx fixture_present; then printf 'agentgateway-write\\ndefault-roles-edani\\n'
                else printf 'default-roles-edani\\n'; fi ;;
              *) printf 'default-roles-edani\\n' ;;
            esac
            ;;
          *) exit 62 ;;
        esac
        exit 0
"""

WRITE_ROLE_FAKE_KCADM = build_fake_kcadm(
    """\
        cfg=""; cli=""; prev=""
        for a in "$@"; do
          [ "$prev" = "--config" ] && cfg="$a"
          [ "$prev" = "--client" ] && cli="$a"
          prev="$a"
        done
        if [ -n "$cli" ] && [ -n "$cfg" ]; then
          printf '{"token": "%s"}\\n' "$FAKE_MCP_TOKEN" > "$cfg"
        fi
        exit 0
""",
    _WRITE_ROLE_GET,
    "      add-roles|remove-roles|create|delete|update)\n        exit 0\n        ;;\n",
    tail="      *) exit 63 ;;\n",
)

# The write-role fake needs the fx() state helper right after the preamble.
WRITE_ROLE_FAKE_KCADM = WRITE_ROLE_FAKE_KCADM.replace(
    "printf '%s %s\\n' \"$command\" \"$*\" >>\"$journal\"\n",
    "printf '%s %s\\n' \"$command\" \"$*\" >>\"$journal\"\nfx() { [ -f \"$state/$1\" ]; }\n",
    1,
)


class GroupFixtureContractMixin:
    """Contract shared by the GROUP-membership fixture hooks:
    skirmbooks-qa-fixture-user.sh (SKIRM-494, qa@e-dani.com in
    /skirmbooks-users), qa-admin-fixture-user.sh (SC-7504, qa-admin@e-dani.com
    in /edani-admins) and agent-jake-user.sh (INFRA-1741, agent-jake@e-dani.com
    in /dashboard-viewers and never in /company-operator). They differ only in
    the fact granted (and, for the third, denied), so the flows they run are
    the same code (fixture-user-common.sh + group-fixture-user-common.sh) and
    so is the proof: one body here, never a second copy (the org duplicados
    guard forbids the copy, same reason the hook bodies were extracted).

    The class sets: SCRIPT, JOB, CM_NAME, ES_NAME, ITEM, USERNAME, GROUP,
    FIRST_NAME, LAST_NAME, GROUP_OWNER_PHRASE (the owner named in the failure
    when the group is gone) and PASSWORD (a sentinel that must never surface).
    A hook that also denies a group sets FORBIDDEN_GROUP: the forbidden-* tests
    below then run, and the fake resolves the denied group to the harness
    constant "operator-gid".
    The fake kcadm is the shared group-fixture dispatch above, parameterized by
    FAKE_USERNAME/FAKE_GROUP; its group id is the harness constant
    "skirmbooks-users-gid".
    """

    GID_PATH = "update users/fixture-user-id/groups/skirmbooks-users-gid"
    FORBIDDEN_GID_PATH = "delete users/fixture-user-id/groups/operator-gid"
    FORBIDDEN_GROUP = ""

    def complete(self):
        return {"user-exists": "1", "user-groups": self.GROUP + "\n",
                "user-firstname": self.FIRST_NAME + "\n",
                "user-lastname": self.LAST_NAME + "\n"}

    def run_reconciler(self, mode="ensure", fixtures=None, extra_env=None):
        env = {"FIXTURE_PASSWORD": self.PASSWORD, "FAKE_USERNAME": self.USERNAME,
               "FAKE_PASSWORD": self.PASSWORD, "FAKE_GROUP": self.GROUP,
               "FAKE_FORBIDDEN_GROUP": self.FORBIDDEN_GROUP}
        env.update(extra_env or {})
        return run_hook(self.SCRIPT, SKIRMBOOKS_QA_FAKE_KCADM, mode=mode,
                        fixtures=fixtures, extra_env=env)

    # --- ensure -----------------------------------------------------------

    def test_ensure_creates_the_user_then_applies_password_and_grants_membership(self):
        result, journal, state = self.run_reconciler("ensure")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"present":true', result.stdout)
        self.assertIn('"created":true', result.stdout)
        self.assertIn('"username":"%s"' % self.USERNAME, result.stdout)
        self.assertIn('"group":"%s"' % self.GROUP, result.stdout)
        self.assertIn("create users", journal)
        self.assertIn("set-password", journal)
        self.assertIn(self.GID_PATH, journal)
        self.assertIn(self.GROUP, state.get("user-groups", ""))
        # The membership write is followed by a re-read (SC-1215 post-assertion).
        self.assertGreater(
            journal.rindex("get users/fixture-user-id/groups"),
            journal.index(self.GID_PATH),
        )

    def test_ensure_sets_the_profile_names_when_creating_the_user(self):
        # OWU-76: a user without firstName/lastName is sent to Update Account
        # Information at login. The names are part of the create itself.
        result, journal, _ = self.run_reconciler("ensure")
        self.assertEqual(0, result.returncode, result.stderr)
        create_line = next(l for l in journal.splitlines() if l.startswith("create users"))
        self.assertIn("firstName=%s" % self.FIRST_NAME, create_line)
        self.assertIn("lastName=%s" % self.LAST_NAME, create_line)
        self.assertIn("requiredActions=[]", create_line)
        self.assertIn("emailVerified=true", create_line)

    def test_ensure_is_a_noop_on_a_complete_fixture(self):
        result, journal, _ = self.run_reconciler("ensure", fixtures=self.complete())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"created":false', result.stdout)
        self.assertIn('"changed":false', result.stdout)
        self.assertNotIn("create users", journal)
        self.assertNotIn(self.GID_PATH, journal)
        # The password is re-applied on every sync (Keycloak == 1Password).
        self.assertIn("set-password", journal)

    def test_ensure_grants_membership_when_missing(self):
        fixtures = self.complete()
        del fixtures["user-groups"]
        result, journal, state = self.run_reconciler("ensure", fixtures=fixtures)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"changed":true', result.stdout)
        self.assertIn(self.GID_PATH, journal)
        self.assertIn(self.GROUP, state.get("user-groups", ""))

    def test_ensure_post_assertion_fails_when_the_membership_write_silently_noops(self):
        # SC-1215: a 0-exit write that did not land must be caught by the
        # post-ensure read, not reported as granted.
        fixtures = self.complete()
        del fixtures["user-groups"]
        fixtures["membership-silent-noop"] = "1"
        result, _, state = self.run_reconciler("ensure", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("post-ensure assertion failed", result.stderr)
        self.assertNotIn(self.GROUP, state.get("user-groups", ""))

    def test_ensure_surfaces_server_reply_on_membership_write_failure(self):
        fixtures = self.complete()
        del fixtures["user-groups"]
        fixtures["membership-fail"] = "1"
        result, _, _ = self.run_reconciler("ensure", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("server replied", result.stderr)

    def test_ensure_refuses_to_create_the_group_it_does_not_own(self):
        # The group belongs to another owner (a wave-21 hook, or the realm
        # itself): missing here means the trunk moved — fail loud, never mint
        # it from a fixture hook.
        result, journal, _ = self.run_reconciler("ensure", fixtures={"group-missing": "1"})
        self.assertNotEqual(0, result.returncode)
        self.assertIn(self.GROUP_OWNER_PHRASE, result.stderr)
        self.assertNotIn("create groups", journal)

    def test_ensure_fails_before_any_mutation_without_the_password(self):
        result, journal, _ = self.run_reconciler("ensure",
                                                 extra_env={"FIXTURE_PASSWORD": ""})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("FIXTURE_PASSWORD is empty", result.stderr)
        self.assertNotIn("create users", journal)
        self.assertNotIn("update", journal)

    def test_ensure_fails_closed_when_the_username_is_ambiguous(self):
        # Two users with the exact username is a realm the contract does not
        # describe: it must never be mistaken for "absent" (which would
        # create a user).
        result, journal, _ = self.run_reconciler("ensure", fixtures={"two-users": "1"})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("does not resolve to at most one user", result.stderr)
        self.assertNotIn("create users", journal)

    def test_password_never_reaches_argv_stdout_or_stderr(self):
        result, journal, _ = self.run_reconciler("ensure")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn(self.PASSWORD, journal)
        self.assertNotIn(self.PASSWORD, result.stdout)
        self.assertNotIn(self.PASSWORD, result.stderr)

    def test_environment_cannot_point_the_hook_at_another_identity(self):
        for var, value in (("USERNAME", "otro@e-dani.com"),
                           ("USER_GROUP", "/edani-operators"),
                           ("REALM", "master")):
            result, journal, _ = self.run_reconciler("ensure", extra_env={var: value})
            self.assertNotEqual(0, result.returncode, "%s=%s was accepted" % (var, value))
            self.assertIn("is immutable for this reconciler", result.stderr)
            self.assertNotIn("create users", journal)

    # --- audit and rollback -----------------------------------------------

    def test_audit_passes_on_a_complete_fixture_and_mutates_nothing(self):
        result, journal, _ = self.run_reconciler("audit", fixtures=self.complete())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"present":true', result.stdout)
        self.assertNotIn("create", journal)
        self.assertNotIn("update", journal)
        self.assertNotIn("set-password", journal)

    def test_audit_fails_when_the_membership_is_missing(self):
        fixtures = self.complete()
        del fixtures["user-groups"]
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("is not a member of " + self.GROUP, result.stderr)

    def test_rollback_removes_membership_and_disables_never_deletes(self):
        result, journal, state = self.run_reconciler("rollback", fixtures=self.complete())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("delete users/fixture-user-id/groups/skirmbooks-users-gid", journal)
        self.assertNotIn(self.GROUP, state.get("user-groups", ""))
        self.assertIn("user-disabled", state)
        # Deleting a principal is the CTO's decision: never here.
        self.assertNotIn("delete users/fixture-user-id\n", journal)

    def test_rollback_is_idempotent_on_an_absent_user(self):
        result, journal, _ = self.run_reconciler("rollback")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"present":false', result.stdout)
        self.assertNotIn("create", journal)

    # --- the optional denied group (INFRA-1741) ----------------------------

    def skip_unless_forbidden(self):
        if not self.FORBIDDEN_GROUP:
            self.skipTest("this fixture grants one group and denies none")

    def test_ensure_removes_the_user_from_the_forbidden_group(self):
        self.skip_unless_forbidden()
        fixtures = self.complete()
        fixtures["user-groups"] = self.GROUP + "\n" + self.FORBIDDEN_GROUP + "\n"
        result, journal, state = self.run_reconciler("ensure", fixtures=fixtures)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"changed":true', result.stdout)
        self.assertIn(self.FORBIDDEN_GID_PATH, journal)
        self.assertNotIn(self.FORBIDDEN_GROUP, state.get("user-groups", ""))
        # The removal write is followed by a re-read (SC-1215 post-assertion).
        self.assertGreater(
            journal.rindex("get users/fixture-user-id/groups"),
            journal.index(self.FORBIDDEN_GID_PATH),
        )

    def test_ensure_surfaces_server_reply_on_forbidden_removal_failure(self):
        self.skip_unless_forbidden()
        fixtures = self.complete()
        fixtures["user-groups"] = self.FORBIDDEN_GROUP + "\n"
        fixtures["forbidden-removal-fail"] = "1"
        result, _, _ = self.run_reconciler("ensure", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("server replied", result.stderr)

    def test_ensure_post_assertion_fails_when_the_forbidden_removal_silently_noops(self):
        # SC-1215: a 0-exit DELETE that left the membership in place must be
        # caught by the post-read, not reported as removed.
        self.skip_unless_forbidden()
        fixtures = self.complete()
        fixtures["user-groups"] = self.FORBIDDEN_GROUP + "\n"
        fixtures["forbidden-removal-silent-noop"] = "1"
        result, _, state = self.run_reconciler("ensure", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("post-ensure assertion failed", result.stderr)
        self.assertIn(self.FORBIDDEN_GROUP, state.get("user-groups", ""))

    def test_audit_fails_when_the_user_is_in_the_forbidden_group(self):
        self.skip_unless_forbidden()
        fixtures = self.complete()
        fixtures["user-groups"] = self.GROUP + "\n" + self.FORBIDDEN_GROUP + "\n"
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("is still a member of " + self.FORBIDDEN_GROUP, result.stderr)

    def test_rollback_never_readds_the_forbidden_group(self):
        # Undoing the deny half on rollback would itself grant operator:
        # rollback removes the granted membership and disables, nothing else.
        self.skip_unless_forbidden()
        fixtures = self.complete()
        fixtures["user-groups"] = self.GROUP + "\n"
        result, journal, _ = self.run_reconciler("rollback", fixtures=fixtures)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("update users/fixture-user-id/groups/operator-gid", journal)

    def test_environment_cannot_point_the_forbidden_group(self):
        self.skip_unless_forbidden()
        result, journal, _ = self.run_reconciler(
            "ensure", extra_env={"FORBIDDEN_GROUP": "/edani-admins"})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("is immutable for this reconciler", result.stderr)
        self.assertNotIn("create users", journal)

    # --- static: the hook, its Job and its declarations -------------------

    def test_script_pins_its_identity(self):
        # The guard lives in group-fixture-user-common.sh; the hook still owns
        # the literals it compares against, as plain assignments the
        # environment cannot move.
        code = self.SCRIPT.read_text()
        self.assertIn('USERNAME_PIN="%s"' % self.USERNAME, code)
        self.assertIn('USER_GROUP_PIN="%s"' % self.GROUP, code)
        self.assertIn('REALM_PIN="edani"', code)
        self.assertIn("group_fixture_main", code)

    def test_script_shares_the_fixture_machinery(self):
        # The duplicados guard forced the extraction: the fixture flows and the
        # group grant come from the shared libs, never from a local copy.
        code = self.SCRIPT.read_text()
        self.assertIn('. "${0%/*}/fixture-user-common.sh"', code)
        self.assertIn('. "${0%/*}/group-fixture-user-common.sh"', code)
        for body in ("resolve_user_id() {", "apply_password() {", "fixture_grant_extra() {"):
            self.assertNotIn(body, code)

    def test_job_manifest_is_hardened(self):
        assert_job_hardened(self, self.JOB.read_text())

    def test_job_wires_the_group_and_the_password_secret(self):
        manifest = self.JOB.read_text()
        self.assertIn("value: " + self.GROUP, manifest)
        self.assertIn("value: " + self.USERNAME, manifest)
        self.assertIn("name: " + self.ES_NAME, manifest)
        self.assertIn("key: FIXTURE_PASSWORD", manifest)
        self.assertIn("name: " + self.CM_NAME, manifest)
        self.assertIn('command: ["/bin/sh", "/opt/bootstrap/%s"]' % self.SCRIPT.name,
                      manifest)

    def test_external_secret_reads_the_onepassword_item(self):
        manifest = self.JOB.read_text()
        self.assertIn("kind: ExternalSecret", manifest)
        self.assertIn("name: " + self.ES_NAME, manifest)
        self.assertIn("key: %s/password" % self.ITEM, manifest)
        self.assertIn("refreshPolicy: OnChange", manifest)
        self.assertIn("kind: ClusterSecretStore", manifest)

    def test_kustomization_registers_the_resource_and_the_configmap(self):
        kustomization = (BASE / "kustomization.yaml").read_text()
        self.assertIn(self.JOB.name, kustomization)
        self.assertIn("name: " + self.CM_NAME, kustomization)
        self.assertIn("%s=scripts/%s" % (self.SCRIPT.name, self.SCRIPT.name), kustomization)
        self.assertIn("group-fixture-user-common.sh=scripts/group-fixture-user-common.sh",
                      kustomization)

    def test_catalog_declarations_keep_the_drift_sweep_green(self):
        # The same facts tests/test_keycloak_rbac_grant_declaration_contract.py
        # enforces from the manifest: the grantee is declared in PRINCIPALS.md
        # and in the grantees of default-roles-edani in ROLES.yaml.
        principals = (BASE / "PRINCIPALS.md").read_text()
        self.assertIn('"username": "%s"' % self.USERNAME, principals)
        roles = json.loads((BASE / "ROLES.yaml").read_text())
        default = next(r for r in roles["roles"] if r["name"] == "default-roles-edani")
        self.assertIn(self.USERNAME, default["grantees"])
