"""INFRA-1894: contract of the orca-pods admission policies (platform/kyverno/orca-pods-admission.yaml).

Security's condition on pocharlies-org/orca-pods#40: in namespace orca, the two daemons
(system:serviceaccount:paseo:orca-atlantic and
system:serviceaccount:orca:orca-atlantic-pods-daemon) may only create recipe-shaped pods
(workspace label, workspace or repo reader ServiceAccount, Pod Security restricted, project Secrets only),
and may only patch/delete/exec the pods carrying the workspace label. The accounts and allowed
Secrets are not copied here: the chart orca-pods publishes them in the non-secret ConfigMap
orca-atlantic-pods-admission and the policy reads it with resource.Get (fail closed if it is
missing or incomplete). `pods/log` cannot be constrained by admission (GET never reaches a
webhook), as noted in the policy header.

The behaviour of the CREATE rules is exercised offline by tests/kyverno/orca-pods/run-offline.sh
(Kyverno CLI v1.18.x, with context.yaml mocking the chart ConfigMap); UPDATE, DELETE and
pods/exec are tested after merge by tests/kyverno/orca-pods/run-live.sh. This file pins the
shape that must not drift and the fixtures.
"""
import ast
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
POLICY_FILE = ROOT / "platform" / "kyverno" / "orca-pods-admission.yaml"
FIXTURES = ROOT / "tests" / "kyverno" / "orca-pods"
SA_PASEO = "system:serviceaccount:paseo:orca-atlantic"
SA_DAEMON = "system:serviceaccount:orca:orca-atlantic-pods-daemon"
ADMISSION_CM = "orca-atlantic-pods-admission"
ADMISSION_CM_KEYS = (
    "jira-accounts",
    "jira-secrets",
    "workspace-secrets",
    "project-secrets",
    "aux-secrets",
    "git-secret-prefix",
    "git-write-secret-prefix",
    "repo-owner",
)


def policies():
    return {
        d["metadata"]["name"]: d
        for d in yaml.safe_load_all(POLICY_FILE.read_text())
        if d
    }


def variable(doc, name):
    return next(v["expression"] for v in doc["spec"]["variables"] if v["name"] == name)


class TestOrcaPodsAdmissionPolicyContract(unittest.TestCase):
    def setUp(self):
        self.pols = policies()
        self.create = self.pols["orca-pods-workspace-create"]

    def test_in_kustomization(self):
        self.assertIn("platform/kyverno/orca-pods-admission.yaml", (ROOT / "kustomization.yaml").read_text())

    def test_four_validating_policies_deny_fail_closed_and_scoped(self):
        self.assertEqual(set(self.pols), {
            "orca-pods-workspace-create",
            "orca-pods-workspace-update",
            "orca-pods-workspace-delete",
            "orca-pods-workspace-exec",
        })
        for name, pol in self.pols.items():
            spec = pol["spec"]
            self.assertEqual(spec["validationActions"], ["Deny"], name)
            self.assertEqual(spec["failurePolicy"], "Fail", name)
            self.assertEqual(spec.get("webhookConfiguration"), {"timeoutSeconds": 5}, name)
            self.assertIs(spec["evaluation"]["background"]["enabled"], False, name)
            self.assertEqual(spec["autogen"]["podControllers"]["controllers"], [], name)
            selector = spec["matchConstraints"]["namespaceSelector"]["matchExpressions"]
            self.assertEqual(
                selector,
                [{"key": "kubernetes.io/metadata.name", "operator": "In", "values": ["orca"]}],
                name,
            )
            conditions = {c["name"]: c["expression"] for c in spec["matchConditions"]}
            self.assertNotIn("orca-namespace", conditions, name)
            expr = " ".join(conditions.values())
            self.assertIn(SA_PASEO, expr, name)
            self.assertIn(SA_DAEMON, expr, name)

    def test_create_rule_shape_restricted_and_secrets(self):
        rule = self.create["spec"]["matchConstraints"]["resourceRules"][0]
        self.assertEqual((rule["apiGroups"], rule["resources"], rule["operations"]), ([""], ["pods"], ["CREATE"]))
        texto = " ".join(
            v["expression"]
            for v in self.create["spec"]["variables"] + self.create["spec"]["validations"]
        )
        for needle in (
            "app.kubernetes.io/name",
            "orca-pods-workspace",
            "orca-atlantic-pods-workspace",
            "automountServiceAccountToken",
            "runAsNonRoot",
            "seccompProfile",
            "allowPrivilegeEscalation",
            "capabilities",
            "NET_BIND_SERVICE",
            "hostNetwork",
            "persistentVolumeClaim",
            "configMap",
            "variables.allowedSecrets",
            "secretKeyRef",
            "secretRef",
            "imagePullSecrets",
            "-subir",
            "-reclamar",
            "-borrar",
        ):
            self.assertIn(needle, texto, needle)

    def test_create_reads_chart_configmap_and_does_not_copy_lists(self):
        self.assertIn(
            "resource.Get('v1', 'configmaps', 'orca', 'orca-atlantic-pods-admission')",
            variable(self.create, "admission"),
        )
        ready = variable(self.create, "admissionReady")
        for key in ADMISSION_CM_KEYS:
            self.assertIn(f"'{key}'", ready, key)
        validations = [v["expression"] for v in self.create["spec"]["validations"]]
        self.assertIn("variables.admissionReady", validations)

        for name, key in (
            ("jiraAccounts", "jira-accounts"),
            ("jiraEntries", "jira-secrets"),
            ("workspaceSecrets", "workspace-secrets"),
            ("projectEntries", "project-secrets"),
            ("auxSecrets", "aux-secrets"),
            ("gitSecret", "git-secret-prefix"),
            ("gitWriteSecret", "git-write-secret-prefix"),
            ("repoPrefix", "repo-owner"),
        ):
            self.assertIn(f"variables.admissionData['{key}']", variable(self.create, name), name)
        self.assertIn("variables.jiraAccounts", variable(self.create, "jiraMatch"))

        allowed = variable(self.create, "allowedSecrets")
        for name in (
            "variables.auxSecrets",
            "variables.workspaceSecrets",
            "variables.gitSecret",
            "variables.gitWriteSecret",
            "variables.projectSecrets",
            "variables.jiraSecret",
            "variables.jiraExtraSecrets",
        ):
            self.assertIn(name, allowed, name)
        # El repo (y con él los Secrets de git por proyecto) sale del REPO_URL del Pod.
        self.assertIn("REPO_URL", variable(self.create, "repoUrl"))
        self.assertIn("orca-pods/copia-de", variable(self.create, "aux"))

        # INFRA-1916 e INFRA-1886: las únicas excepciones escritas en la policy.
        self.assertEqual(
            " ".join(variable(self.create, "jiraExtraAccounts").split()),
            "variables.jiraCuenta == 'maker' ? ['architect', 'qa'] : "
            "variables.jiraCuenta == 'cto' ? ['architect', 'maker', 'pm', 'qa', 'security'] : []",
        )
        self.assertIn("variables.jiraEntries", variable(self.create, "jiraExtraSecrets"))

        source = POLICY_FILE.read_text()
        for literal in (
            "'it'",
            "'secretaria'",
            "'supervisor'",
            "'tech-lead'",
            "'orca-atlantic-pods-git'",
            "'orca-ws-litellm-messages'",
            "'orca-atlantic-turno'",
            "'orca-atlantic-pods-jira-'",
        ):
            self.assertNotIn(literal, source, literal)

    def test_reader_accounts_match_their_rbac_and_only_read(self):
        """INFRA-1886: la lista de la policy y platform/orca-pods-rbac/ son la misma, y los Roles solo leen lo firmado."""
        readers = variable(self.create, "readerAccounts")
        expected = {
            "dgx-messages": ("orca-pods-lectura-dgx-messages", "messages", "dgx-messages"),
            "k8s-company-crm-pocharlies": ("orca-pods-lectura-company-crm", "company-crm", "company-crm"),
        }
        self.assertEqual(ast.literal_eval(readers), {repo: sa for repo, (sa, _, _) in expected.items()})
        ficheros = {f"platform/orca-pods-rbac/{p.name}" for p in (ROOT / "platform/orca-pods-rbac").iterdir()}
        kustomization = yaml.safe_load((ROOT / "kustomization.yaml").read_text())["resources"]
        self.assertEqual(ficheros, {r for r in kustomization if r.startswith("platform/orca-pods-rbac")})
        docs = [d for f in ficheros for d in yaml.safe_load_all((ROOT / f).read_text())]
        self.assertEqual(sorted(d["kind"] for d in docs), sorted(["ServiceAccount", "Role", "RoleBinding"] * 2 + ["Role", "RoleBinding"] * 2))
        read = ["get", "list", "watch"]
        for sa, namespace, app in expected.values():
            mine = {(d["kind"], d["metadata"]["namespace"]): d for d in docs if d["metadata"]["name"] == sa}
            self.assertIs(mine["ServiceAccount", "orca"]["automountServiceAccountToken"], False)
            for ns in (namespace, "argocd"):
                binding = mine["RoleBinding", ns]
                self.assertEqual(binding["subjects"], [{"kind": "ServiceAccount", "name": sa, "namespace": "orca"}])
                self.assertEqual((binding["roleRef"]["kind"], binding["roleRef"]["name"]), ("Role", sa))
            self.assertEqual(mine["Role", namespace]["rules"], [
                {"apiGroups": [""], "resources": ["pods", "services", "endpoints", "events"], "verbs": read},
                {"apiGroups": [""], "resources": ["pods/log"], "verbs": ["get"]},
                {"apiGroups": ["apps"], "resources": ["deployments", "replicasets"], "verbs": read},
                {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": read},
                {"apiGroups": ["discovery.k8s.io"], "resources": ["endpointslices"], "verbs": read},
            ])
            self.assertEqual(mine["Role", "argocd"]["rules"], [
                {"apiGroups": ["argoproj.io"], "resources": ["applications"], "resourceNames": [app], "verbs": read},
            ])

    def test_update_and_delete_only_touch_workspace_labeled_pods(self):
        upd = self.pols["orca-pods-workspace-update"]
        rule = upd["spec"]["matchConstraints"]["resourceRules"][0]
        self.assertEqual((rule["resources"], rule["operations"]), (["pods"], ["UPDATE"]))
        self.assertIn("oldObject.metadata.labels", variable(upd, "oldLabel"))
        self.assertIn("object.metadata.labels", variable(upd, "newLabel"))
        expr = " ".join(v["expression"] for v in upd["spec"]["validations"])
        self.assertIn("variables.oldLabel == 'orca-pods-workspace'", expr)
        self.assertIn("variables.newLabel == 'orca-pods-workspace'", expr)

        dele = self.pols["orca-pods-workspace-delete"]
        rule = dele["spec"]["matchConstraints"]["resourceRules"][0]
        self.assertEqual((rule["resources"], rule["operations"]), (["pods"], ["DELETE"]))
        self.assertIn("oldObject.metadata.labels", variable(dele, "oldLabel"))
        self.assertFalse(any(v["name"] == "newLabel" for v in dele["spec"]["variables"]))
        expr = " ".join(v["expression"] for v in dele["spec"]["validations"])
        self.assertEqual(expr, "variables.oldLabel == 'orca-pods-workspace'")

    def test_exec_reads_target_pod_and_checks_workspace_label(self):
        ex = self.pols["orca-pods-workspace-exec"]
        rule = ex["spec"]["matchConstraints"]["resourceRules"][0]
        self.assertEqual((rule["apiGroups"], rule["resources"], rule["operations"]), ([""], ["pods/exec"], ["CONNECT"]))
        self.assertIn("resource.Get('v1', 'pods', request.namespace, request.name)", variable(ex, "target"))
        self.assertIn("variables.target.metadata.labels", variable(ex, "targetLabel"))
        (validation,) = ex["spec"]["validations"]
        self.assertIn("variables.targetLabel == 'orca-pods-workspace'", validation["expression"])

    def test_log_is_documented_as_not_coverable_by_admission(self):
        texto = POLICY_FILE.read_text()
        self.assertIn("pods/log", texto)
        self.assertIn("GET", texto)

    def test_infra_1892_is_documented_as_denied_today(self):
        texto = POLICY_FILE.read_text()
        self.assertIn("INFRA-1892", texto)
        self.assertIn("hoy esta policy deniega ese pod", texto)

    def test_offline_context_mocks_the_chart_configmap(self):
        ctx = yaml.safe_load((FIXTURES / "context.yaml").read_text())
        cm = ctx["spec"]["resources"][0]
        self.assertEqual(cm["kind"], "ConfigMap")
        self.assertEqual(
            (cm["metadata"]["namespace"], cm["metadata"]["name"]),
            ("orca", ADMISSION_CM),
        )
        for key in ADMISSION_CM_KEYS:
            self.assertIn(key, cm["data"], key)

    def test_fixtures_cover_both_service_accounts_both_aux_pods_and_local_disk(self):
        names = {p.stem for p in FIXTURES.glob("*.yaml")}
        for expected in (
            "allow-recipe-workspace-paseo-sa",
            "allow-recipe-workspace-daemon-sa",
            "allow-recipe-workspace-atlantic-local-disk",
            "allow-aux-subir",
            "allow-aux-reclamar",
            "allow-aux-borrar",
            "deny-pod-other-sa",
            "deny-pod-missing-label",
            "deny-secret-orca-atlantic-pods-wildcard",
            "deny-secret-outside-project-list",
            "deny-secret-other-project",
            "deny-secret-env-not-allowed",
            "deny-jira-wrong-account",
            "allow-jira-maker-qa-architect",
            "deny-jira-maker-security",
            "deny-jira-maker-it",
            "allow-jira-cto-extras",
            "allow-lectura-dgx-messages",
            "allow-lectura-company-crm",
            "deny-lectura-otro-repo",
            "deny-lectura-repo-sin-cuenta",
            "deny-lectura-auxiliar",
            "deny-lectura-segundo-contenedor",
            "deny-lectura-init-orca",
            "deny-lectura-repo-url-repetido",
            "deny-lectura-repo-url-otro-contenedor",
            "deny-lectura-procesos-compartidos",
            "deny-jira-cto-it",
            "deny-jira-cto-secretaria",
            "deny-jira-cto-supervisor",
            "deny-jira-cto-tech-lead",
            "deny-jira-qa-architect",
            "deny-jira-env",
            "deny-jira-envfrom",
            "deny-pod-privileged",
            "deny-pod-hostpath",
            "deny-pod-automount-token",
            "deny-pod-projected-audience",
            "deny-aux-projected",
            "deny-secret-aux-reclamar",
            "deny-aux-other-suffix",
        ):
            self.assertIn(expected, names)
        users = {
            p.read_text().splitlines()[0].removeprefix("# user: ")
            for p in FIXTURES.glob("*.yaml")
            if p.read_text().startswith("# user: ")
        }
        self.assertIn(SA_PASEO, users)
        self.assertIn(SA_DAEMON, users)

    def test_atlantic_local_disk_fixture_has_expected_shape(self):
        doc = yaml.safe_load((FIXTURES / "allow-recipe-workspace-atlantic-local-disk.yaml").read_text())
        spec = doc["spec"]
        self.assertEqual(spec["nodeSelector"]["kubernetes.io/hostname"], "atlantic")
        self.assertEqual(spec["priorityClassName"], "resident")
        self.assertEqual(spec["initContainers"][0]["name"], "restaurar")
        self.assertNotIn("orca-pods/mac-workspace", doc["metadata"].get("labels", {}))

    def test_live_test_script_is_versioned(self):
        live = FIXTURES / "run-live.sh"
        self.assertTrue(live.is_file())
        self.assertTrue(live.stat().st_mode & 0o111)
        text = live.read_text()
        for needle in ("--as=", "--dry-run=server", "exec", "patch", "delete", ADMISSION_CM):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
