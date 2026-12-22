"""INFRA-1894: contract of the orca-pods admission policies (platform/kyverno/orca-pods-admission.yaml).

Security's condition on pocharlies-org/orca-pods#40: in namespace orca, the two daemons
(system:serviceaccount:paseo:orca-atlantic and
system:serviceaccount:orca:orca-atlantic-pods-daemon) may only create recipe-shaped pods
(workspace label, workspace ServiceAccount, Pod Security restricted, project Secrets only,
never an orca-atlantic-pods-* outside the exact list the recipe mounts), and may only
patch/delete/exec the pods carrying the workspace label. `pods/log` cannot be constrained by
admission (GET never reaches a webhook), as noted in the policy header.

The behaviour of the CREATE rules is exercised offline by tests/kyverno/orca-pods/run-offline.sh
(Kyverno CLI v1.18.x); this file pins the shape that must not drift and the fixtures.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
POLICY_FILE = ROOT / "platform" / "kyverno" / "orca-pods-admission.yaml"
FIXTURES = ROOT / "tests" / "kyverno" / "orca-pods"
SA_PASEO = "system:serviceaccount:paseo:orca-atlantic"
SA_DAEMON = "system:serviceaccount:orca:orca-atlantic-pods-daemon"
# Los `orca-atlantic-pods-*` que la receta monta de verdad con
# k8s-orca-pocharlies/values/orca-atlantic-pods.yaml (pod_manifest + estado_pod_manifest).
# Si cambian, este test obliga a actualizar la lista exacta de la policy y a avisar a security.
NEEDED_PODS_SECRETS = (
    "orca-atlantic-pods-git",
    "orca-atlantic-pods-agentgateway",
    "orca-atlantic-pods-hindsight",
)
JIRA_ACCOUNTS = (
    "maker", "cto", "tech-lead", "architect", "qa",
    "it", "security", "pm", "secretaria", "supervisor",
)
NOT_MOUNTED_PODS_SECRETS = (
    "orca-atlantic-pods-github-app-key",
    "orca-atlantic-pods-github-write-app-key",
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
            "-borrar",
        ):
            self.assertIn(needle, texto, needle)

    def test_allowed_secrets_list_is_exact_and_project_bound(self):
        allowed = variable(self.create, "allowedSecrets")
        for secret in NEEDED_PODS_SECRETS:
            self.assertIn(secret, allowed, secret)
        cuentas = variable(self.create, "jiraCuentas")
        for cuenta in JIRA_ACCOUNTS:
            self.assertIn(f"'{cuenta}'", cuentas, cuenta)
        self.assertIn("'orca-atlantic-pods-jira-' + variables.jiraCuenta", allowed)
        for secret in NOT_MOUNTED_PODS_SECRETS:
            self.assertNotIn(secret, allowed, secret)
        self.assertNotIn("orca-atlantic-pods-*", allowed)
        for needle in (
            "'orca-ws-git-' + variables.repo",
            "'orca-ws-gitw-' + variables.repo",
            "orca-ws-litellm-messages",
            "orca-ws-litellm-soporte-skirmshop",
            "orca-atlantic-turno",
            "orca-atlantic-litellm",
            "orca-atlantic-estado-s3",
            "orca-atlantic-pods-jira-' + variables.jiraCuenta",
            "'orca-atlantic-estado-s3'",
        ):
            self.assertIn(needle, allowed, needle)
        # El repo (y con él los Secrets por proyecto) sale del REPO_URL del Pod.
        self.assertIn("REPO_URL", variable(self.create, "repoUrl"))
        self.assertIn("https://github.com/pocharlies-org/", variable(self.create, "repoRaw"))
        self.assertIn("orca-pods/copia-de", variable(self.create, "aux"))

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

    def test_fixtures_cover_both_service_accounts_and_both_aux_pods(self):
        names = {p.stem for p in FIXTURES.glob("*.yaml")}
        for expected in (
            "allow-recipe-workspace-paseo-sa",
            "allow-recipe-workspace-daemon-sa",
            "allow-aux-subir",
            "allow-aux-borrar",
            "deny-pod-other-sa",
            "deny-pod-missing-label",
            "deny-secret-orca-atlantic-pods-wildcard",
            "deny-secret-outside-project-list",
            "deny-secret-other-project",
            "deny-secret-env-not-allowed",
            "deny-jira-wrong-account",
            "deny-pod-privileged",
            "deny-pod-hostpath",
            "deny-pod-automount-token",
        ):
            self.assertIn(expected, names)
        users = {
            p.read_text().splitlines()[0].removeprefix("# user: ")
            for p in FIXTURES.glob("*.yaml")
        }
        self.assertIn(SA_PASEO, users)
        self.assertIn(SA_DAEMON, users)


if __name__ == "__main__":
    unittest.main()
