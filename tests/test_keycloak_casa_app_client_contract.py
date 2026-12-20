"""DGX-2363: contract of the public OIDC client `casa-app` (app casa-ios).

The PostSync reconciler `casa-app-client.sh` owns one IdP fact: the public
client `casa-app` in realm `edani` that opens the native iOS app casa-ios
(pocharlies-org/casa-ios, bundle com.e-dani.casa): Authorization Code + PKCE
S256, exact single redirect `dgx://oauth/callback`, empty webOrigins,
fullScopeAllowed=false, an audience mapper `aud-casa-app` (aud=casa-app in
access and introspection tokens only), and email + groups (full.path) mappers
in the access token. No AgentGateway roles, no grants, no secret.

The functional tests drive the real script against a fake kcadm (POSIX sh,
state in a temp directory) through tests/keycloak_hook_testlib.py. The static
tests pin the Job, its kustomization wiring and the oauth2-proxy extra
audience (the proxy accepts Bearer tokens from casa-ios).
"""

import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from keycloak_hook_testlib import (BASE, COMMON, hook_code, run_hook)  # noqa: E402

SCRIPT = BASE / "scripts" / "casa-app-client.sh"
JOB = BASE / "casa-app-client.yaml"
KUSTOMIZATION = BASE / "kustomization.yaml"
PROXY = BASE / "oauth2-proxy.yaml"

CLIENT = "casa-app"
REDIRECT = "dgx://oauth/callback"

CLIENT_FLAGS = [
    "clientId=casa-app",
    "enabled=true",
    "publicClient=true",
    "standardFlowEnabled=true",
    "implicitFlowEnabled=false",
    "directAccessGrantsEnabled=false",
    "serviceAccountsEnabled=false",
    "fullScopeAllowed=false",
    "protocol=openid-connect",
    'redirectUris=["dgx://oauth/callback"]',
    "webOrigins=[]",
    'attributes."pkce.code.challenge.method"=S256',
]

AUD_MAPPER = [
    "name=aud-casa-app",
    "protocol=openid-connect",
    "protocolMapper=oidc-audience-mapper",
    'config."included.custom.audience"=casa-app',
    'config."access.token.claim"=true',
    'config."id.token.claim"=false',
    'config."introspection.token.claim"=true',
]

EMAIL_MAPPER = [
    "name=casa-app-email",
    "protocol=openid-connect",
    "protocolMapper=oidc-usermodel-attribute-mapper",
    'config."claim.name"=email',
    'config."user.attribute"=email',
    'config."access.token.claim"=true',
    'config."id.token.claim"=false',
    'config."userinfo.token.claim"=true',
    'config."introspection.token.claim"=true',
]

GROUPS_MAPPER = [
    "name=casa-app-groups",
    "protocol=openid-connect",
    "protocolMapper=oidc-group-membership-mapper",
    'config."claim.name"=groups',
    'config."full.path"=true',
    'config."access.token.claim"=true',
    'config."id.token.claim"=false',
    'config."userinfo.token.claim"=true',
    'config."introspection.token.claim"=true',
]

FAKE_KCADM = r"""
#!/bin/sh
command="$1"; shift
state="$FAKE_STATE"
printf '%s %s\n' "$command" "$*" >> "$FAKE_JOURNAL"
[ "$command" = config ] && exit 0

endpoint="$1"; shift
fields=""
pending="$state/pending"
rm -f "$pending"; : > "$pending"
prev=""
for a in "$@"; do
  case "$prev" in
    --fields) fields="$a" ;;
    -q)
      case "$a" in
        clientId=*) q_cid="${a#clientId=}" ;;
        userId=*) uid="${a#userId=}" ;;
      esac ;;
  esac
  if [ "$prev" = "-s" ]; then printf '%s\n' "$a" >> "$pending"; fi
  if [ "$a" = "-s" ]; then prev="-s"; else prev="$a"; fi
done

flag() {
  if [ -f "$2" ]; then
    grep -F -- "$1=" "$2" | tail -n 1 | sed 's|^[^=]*=||'
  fi
}

client_doc() {
  r="$(flag redirectUris "$state/client")"; [ -n "$r" ] || r='[]'
  printf '{"clientId":"%s",' "$(flag clientId "$state/client")"
  for f in enabled publicClient standardFlowEnabled implicitFlowEnabled \
           directAccessGrantsEnabled serviceAccountsEnabled fullScopeAllowed; do
    v="$(flag "$f" "$state/client")"; [ -n "$v" ] || v=false
    printf '"%s":%s,' "$f" "$v"
  done
  printf '"redirectUris": %s,' "$r"
  printf '"webOrigins": [],'
  printf '"attributes":{"pkce.code.challenge.method":"%s"}' \
    "$(flag 'attributes."pkce.code.challenge.method"' "$state/client")"
  printf '}\n'
}

mapper_doc() {
  mf="$1"
  printf '{"id":"id-%s","name":"%s","protocol":"openid-connect","protocolMapper":"%s","config":{' \
    "$(flag name "$mf")" "$(flag name "$mf")" "$(flag protocolMapper "$mf")"
  sep=""
  while IFS= read -r line; do
    case "$line" in
      config.*=*)
        k="${line%%=*}"; k="${k#config.}"; k="${k#\"}"; k="${k%\"}"
        v="${line#*=}"
        printf '%s"%s":"%s"' "$sep" "$k" "$v"; sep=","
        ;;
    esac
  done < "$mf"
  printf '}}\n'
}

case "$command" in
  get)
    case "$endpoint" in
      clients)
        if [ -f "$state/client" ]; then
          case "$fields" in *clientId*) printf 'casa-uuid,casa-app\n' ;; *) printf 'casa-uuid\n' ;; esac
        fi
        exit 0
        ;;
      clients/*/protocol-mappers/models)
        for f in "$state"/mapper-*; do
          [ -f "$f" ] || continue
          n="${f##*/mapper-}"
          printf 'id-%s,%s\n' "$n" "$n"
        done
        exit 0
        ;;
      clients/*/protocol-mappers/models/*)
        n="${endpoint##*/}"; n="${n#id-}"
        [ -f "$state/mapper-$n" ] || exit 1
        mapper_doc "$state/mapper-$n"
        exit 0
        ;;
      clients/*/evaluate-scopes/*)
        if [ -f "$state/token" ]; then cat "$state/token"; else
          printf '{"azp":"casa-app","aud":"casa-app","email":"me@e-dani.com","groups":["/edani-admins"]}\n'
        fi
        exit 0
        ;;
      clients/*)
        [ -f "$state/client" ] || exit 1
        case "$fields" in
          "") client_doc ;;
          id) printf 'casa-uuid\n' ;;
          *) flag "$fields" "$state/client" ;;
        esac
        exit 0
        ;;
      *) exit 64 ;;
    esac
    ;;
  create)
    case "$endpoint" in
      clients)
        [ -f "$state/create-fail" ] && exit 1
        cp "$pending" "$state/client"
        exit 0
        ;;
      clients/*/protocol-mappers/models)
        n="$(flag name "$pending")"; [ -n "$n" ] || exit 2
        cp "$pending" "$state/mapper-$n"
        exit 0
        ;;
      *) exit 64 ;;
    esac
    ;;
  update)
    case "$endpoint" in
      clients/*/protocol-mappers/models/*)
        n="$(flag name "$pending")"; [ -n "$n" ] || exit 2
        cp "$pending" "$state/mapper-$n"
        exit 0
        ;;
      clients/*)
        cp "$pending" "$state/client"
        exit 0
        ;;
      *) exit 64 ;;
    esac
    ;;
  *) exit 64 ;;
esac
"""


def complete_fixtures():
    lines = list(CLIENT_FLAGS)
    return {
        "client": "\n".join(lines) + "\n",
        "mapper-aud-casa-app": "\n".join(AUD_MAPPER) + "\n",
        "mapper-casa-app-email": "\n".join(EMAIL_MAPPER) + "\n",
        "mapper-casa-app-groups": "\n".join(GROUPS_MAPPER) + "\n",
    }


class CasaAppClientFunctionalTest(unittest.TestCase):
    def run_reconciler(self, mode="ensure", fixtures=None, extra_env=None):
        return run_hook(SCRIPT, FAKE_KCADM, mode=mode, fixtures=fixtures,
                        extra_env=extra_env)

    def test_ensure_creates_client_mappers_and_verifies(self):
        result, journal, state = self.run_reconciler("ensure")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"verdict":"ensure done"', result.stdout)
        flags = state["client"]
        for expected in (
            "publicClient=true",
            "standardFlowEnabled=true",
            "implicitFlowEnabled=false",
            "directAccessGrantsEnabled=false",
            "serviceAccountsEnabled=false",
            "fullScopeAllowed=false",
            'redirectUris=["dgx://oauth/callback"]',
            "webOrigins=[]",
            'attributes."pkce.code.challenge.method"=S256',
        ):
            self.assertIn(expected, flags)
        for mapper in ("aud-casa-app", "casa-app-email", "casa-app-groups"):
            self.assertIn("mapper-" + mapper, state)
        self.assertIn("create clients", journal)
        self.assertIn("evaluate-scopes/generate-example-access-token", journal)
        # Never touches AgentGateway roles or grants.
        self.assertNotIn("add-roles", journal)
        self.assertNotIn("scope-mappings", journal)

    def test_ensure_is_idempotent_on_complete_state(self):
        result, _, _ = self.run_reconciler("ensure", fixtures=complete_fixtures())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"verdict":"ensure done"', result.stdout)

    def test_audit_passes_on_complete_state(self):
        result, _, _ = self.run_reconciler("audit", fixtures=complete_fixtures())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"verdict":"audit done"', result.stdout)

    def test_audit_fails_on_extra_redirect(self):
        fixtures = complete_fixtures()
        fixtures["client"] = fixtures["client"].replace(
            'redirectUris=["dgx://oauth/callback"]',
            'redirectUris=["dgx://oauth/callback","https://evil.example/cb"]')
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("redirectUris is not exactly", result.stderr)

    def test_audit_fails_when_public_client_flag_is_false(self):
        fixtures = complete_fixtures()
        fixtures["client"] = fixtures["client"].replace("publicClient=true", "publicClient=false")
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("client field publicClient expected true", result.stderr)

    def test_audit_fails_when_audience_mapper_is_missing(self):
        fixtures = complete_fixtures()
        del fixtures["mapper-aud-casa-app"]
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("mapper aud-casa-app missing", result.stderr)

    def test_audit_fails_when_groups_mapper_lacks_full_path(self):
        fixtures = complete_fixtures()
        fixtures["mapper-casa-app-groups"] = fixtures["mapper-casa-app-groups"].replace(
            'config."full.path"=true', 'config."full.path"=false')
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("full\\.path is not true", result.stderr)

    def test_audit_fails_when_example_token_lacks_casa_app_audience(self):
        fixtures = complete_fixtures()
        fixtures["token"] = '{"azp":"casa-app","aud":"dgx-app","email":"me@e-dani.com","groups":["/edani-admins"]}\n'
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("no aud casa-app", result.stderr)

    def test_audit_fails_when_example_token_lacks_email(self):
        fixtures = complete_fixtures()
        fixtures["token"] = '{"azp":"casa-app","aud":"casa-app","groups":["/edani-admins"]}\n'
        result, _, _ = self.run_reconciler("audit", fixtures=fixtures)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("no email claim", result.stderr)

    def test_rollback_disables_client_and_never_deletes(self):
        result, journal, state = self.run_reconciler("rollback", fixtures=complete_fixtures())
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn('"verdict":"rollback done"', result.stdout)
        self.assertIn("enabled=false", state["client"])
        self.assertNotIn(" delete ", journal)

    def test_environment_cannot_move_the_pinned_identity(self):
        result, journal, _ = self.run_reconciler(
            "ensure", extra_env={"CLIENT_ID": "other-app"})
        self.assertNotEqual(0, result.returncode)
        self.assertIn("CLIENT_ID is immutable", result.stderr)
        self.assertNotIn("create clients", journal)


class CasaAppClientStaticContractTest(unittest.TestCase):
    def test_script_sources_shared_bootstrap_and_lib(self):
        code = SCRIPT.read_text()
        self.assertIn('. "${0%/*}/kc-admin-common.sh"', code)
        self.assertIn('. "${0%/*}/keycloak-reconcile-lib.sh"', code)
        self.assertNotIn("login_admin() {", code)
        self.assertNotIn("upsert_audience_mapper() {", code)
        self.assertNotIn("ensure_role_in_client_scope", code)

    def test_script_only_invokes_image_safe_externals(self):
        # Same audit as BootstrapSourceContractMixin: the hook + its bootstrap
        # (the shared lib's confidential-client JWT helper is not used here).
        code = hook_code(SCRIPT, COMMON)
        for banned in ("awk", "jq ", "python3", "curl", "base64"):
            self.assertNotIn(banned, code, f"{banned} is not safe in the pinned image")

    def test_job_manifest_is_a_hardened_postsync_hook(self):
        manifest = JOB.read_text()
        for expected in (
            "argocd.argoproj.io/hook: PostSync",
            'argocd.argoproj.io/sync-wave: "21"',
            "automountServiceAccountToken: false",
            "runAsNonRoot: true",
            "readOnlyRootFilesystem: true",
            "quay.io/keycloak/keycloak:26.6.2@sha256:",
            "name: keycloak-bootstrap",
            "name: keycloak-casa-app-client",
            'command: ["/bin/sh", "/opt/bootstrap/casa-app-client.sh"]',
            "value: ensure",
            "value: edani",
            "kind: NetworkPolicy",
        ):
            self.assertIn(expected, manifest)
        self.assertNotIn("kind: ExternalSecret", manifest)

    def test_kustomization_registers_job_and_configmap_with_libs(self):
        kustomization = KUSTOMIZATION.read_text()
        self.assertIn("  - casa-app-client.yaml\n", kustomization)
        block = kustomization.split("name: keycloak-casa-app-client", 1)[1].split("  - name:", 1)[0]
        self.assertIn("casa-app-client.sh=scripts/casa-app-client.sh", block)
        self.assertIn("kc-admin-common.sh=scripts/kc-admin-common.sh", block)
        self.assertIn("keycloak-reconcile-lib.sh=scripts/keycloak-reconcile-lib.sh", block)

    def test_oauth2_proxy_accepts_casa_app_audience(self):
        docs = [d for d in yaml.safe_load_all(PROXY.read_text()) if d]
        cm = next(d for d in docs
                  if d.get("kind") == "ConfigMap" and d["metadata"]["name"] == "oauth2-proxy-config")
        cfg = cm["data"]["oauth2_proxy.cfg"]
        lines = [l.strip() for l in cfg.splitlines() if l.strip().startswith("oidc_extra_audiences")]
        self.assertEqual(lines, ['oidc_extra_audiences = [ "dgx-app", "casa-app" ]'])
        self.assertIn("casa-ios", cfg)
        dep = next(d for d in docs if d.get("kind") == "Deployment")
        rev = dep["spec"]["template"]["metadata"]["annotations"]["e-dani.com/config-rev"]
        self.assertIn("casa-app", rev, "config-rev must be bumped so oauth2-proxy reloads the cfg")


if __name__ == "__main__":
    unittest.main()
