"""SC-4304: exercise the same reconciler interface as the GitOps hook, without live writes."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'platform/keycloak-next'
sys.path.insert(0, str(BASE / 'scripts'))
import kc_rbac

spec = importlib.util.spec_from_file_location('leila_grants', BASE / 'scripts/hindsight-leila-grants.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Fake:
    realm = 'edani'

    def __init__(self):
        self.calls = []
        self.role = None
        self.users = {uid: {'id': uid, 'username': name, 'enabled': True} for uid, name in (module.HUMAN,)}
        self.grants = {uid: [] for uid in self.users}
        self.clients = {}
        self.scopes = {}
        self.mappers = []
        self.groups = []
        self.extra_holders = []

    def get(self, path, params=None):
        path = unquote(path)
        if path == 'clients':
            return [copy.deepcopy(c) for c in self.clients.values() if c['clientId'] == params['clientId']]
        if path.startswith('roles/'):
            if self.role is None:
                raise kc_rbac.KcError('missing', status=404)
            if path.endswith('/groups'):
                return self.groups
            if path.endswith('/users'):
                return [self.users[uid] for uid, grants in self.grants.items() if grants] + self.extra_holders
            return self.role
        bits = path.split('/')
        if bits[0] == 'users':
            return self.users[bits[1]] if len(bits) == 2 else copy.deepcopy(self.grants[bits[1]])
        if bits[0] == 'clients':
            if len(bits) == 2:
                return copy.deepcopy(self.clients[bits[1]])
            if bits[2] == 'scope-mappings':
                return copy.deepcopy(self.scopes.get(bits[1], []))
            if bits[2] == 'protocol-mappers':
                return copy.deepcopy(self.mappers)
        raise AssertionError(path)

    def write(self, method, path, body):
        self.calls.append((method, path, copy.deepcopy(body)))
        bits = path.split('/')
        if path == 'roles':
            self.role = {'id': 'leila-role', **body}
        elif bits[0] == 'users':
            self.grants[bits[1]] += body
        elif path == 'clients':
            self.clients['oauth'] = {'id': 'oauth', **body}
        elif len(bits) == 2:
            self.clients[bits[1]].update(body)
        elif bits[2] == 'scope-mappings':
            self.scopes.setdefault(bits[1], []).extend(body)
        elif bits[2] == 'protocol-mappers':
            if method == 'PUT':
                # Keycloak reads the mapping id from the BODY (ClientAdapter.updateProtocolMapper):
                # a PUT whose body lacks it answers HTTP 500, it does not take it from the path.
                assert body.get('id') == bits[4], (body.get('id'), bits[4])
                self.mappers = [dict(body)]
            else:
                self.mappers = [{'id': 'audience', **body}]
        else:
            raise AssertionError(path)


class LeilaGrantsTest(unittest.TestCase):
    def test_only_one_pinned_holder_exact_oauth_scope_and_no_rotation(self):
        fake = Fake()
        module.reconcile(fake)
        module.reconcile(fake)
        self.assertEqual({module.ROLE}, {r['name'] for r in fake.scopes['oauth']})
        self.assertEqual([module.REDIRECT], fake.clients['oauth']['redirectUris'])
        self.assertFalse(fake.clients['oauth']['fullScopeAllowed'])
        self.assertEqual('S256', fake.clients['oauth']['attributes']['pkce.code.challenge.method'])
        self.assertEqual(module.AUDIENCE, fake.mappers[0]['config']['included.custom.audience'])
        for uid in fake.grants:
            self.assertEqual([module.ROLE], [r['name'] for r in fake.grants[uid]])
        raw = json.dumps(fake.calls)
        self.assertNotIn('client-secret', raw)
        self.assertNotIn('hindsight-personal', raw)
        self.assertFalse(any(method == 'DELETE' for method, _, _ in fake.calls))

    def test_identity_mismatch_stops_before_any_write(self):
        for change in ('username', 'enabled', 'sa_human'):
            with self.subTest(change=change):
                fake = Fake()
                if change == 'username':
                    fake.users[module.HUMAN[0]]['username'] = 'not-leila'
                elif change == 'enabled':
                    fake.users[module.HUMAN[0]]['enabled'] = False
                else:
                    fake.users[module.HUMAN[0]]['serviceAccountClientId'] = 'shared'
                with self.assertRaises(ValueError):
                    module.reconcile(fake)
                self.assertEqual([], fake.calls)

    def test_extra_holder_group_or_scope_fails_without_revoking(self):
        for change in ('holder', 'group', 'scope', 'composite'):
            with self.subTest(change=change):
                fake = Fake()
                module.reconcile(fake)
                fake.calls.clear()
                if change == 'holder':
                    fake.extra_holders = [{'id': 'shared'}]
                elif change == 'group':
                    fake.groups = [{'id': 'group'}]
                elif change == 'scope':
                    fake.scopes['oauth'].append({'name': 'agentgateway-read:hindsight-personal'})
                else:
                    fake.role['composite'] = True
                with self.assertRaises(ValueError):
                    module.reconcile(fake)
                self.assertEqual([], fake.calls)

    def test_catalog_and_hook_declare_the_same_pinned_grants(self):
        roles = kc_rbac.load_role_catalog(BASE / 'ROLES.yaml')
        self.assertEqual([module.HUMAN[1]], sorted(roles[module.ROLE]['grantees']))
        # SC-7662: secretaria-skirmshop retired; the shared plane holds it and,
        # since INFRA-1748 and INFRA-1776, the orca-pods test and production
        # instances (the same sessions).
        self.assertEqual(['service-account-agentgateway-mcp', 'service-account-orca-atlantic-pods-agentgateway',
                          'service-account-orca-pods-test-agentgateway'],
                         roles['agentgateway-read:hindsight-shopify-contenido']['grantees'])
        principals = kc_rbac.load_json_block(BASE / 'PRINCIPALS.md')['principals']
        for uid, name in (module.HUMAN,):
            self.assertIn(module.ROLE, next(p for p in principals if p['username'] == name)['realm_roles'])
        manifest = (BASE / 'hindsight-leila-grants.yaml').read_text()
        self.assertIn('secretName: keycloak-automation', manifest)
        self.assertNotIn('keycloak-bootstrap', manifest)
        self.assertNotIn('secretKeyRef', manifest)
        self.assertIn('automountServiceAccountToken: false', manifest)
        self.assertIn('readOnlyRootFilesystem: true', manifest)
        self.assertIn('hindsight-leila-grants.yaml', (BASE / 'kustomization.yaml').read_text())


if __name__ == '__main__':
    unittest.main()
