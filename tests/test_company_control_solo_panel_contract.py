import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "platform" / "kyverno" / "policies.yaml"
KUSTOMIZATION = (ROOT / "kustomization.yaml").read_text()
PANEL_SA = "system:serviceaccount:control-nexus:dgx-dashboard"


def _policy():
    documents = [doc for doc in yaml.safe_load_all(POLICY_PATH.read_text()) if doc]
    return next(
        doc
        for doc in documents
        if doc.get("kind") == "ClusterPolicy"
        and doc.get("metadata", {}).get("name") == "company-control-solo-panel"
    )


def _rules():
    return _policy()["spec"]["rules"]


def _matched_resources(rule):
    return [
        res
        for branch in rule["match"]["any"]
        for res in [branch["resources"]]
    ]


def _deny_conditions(rule):
    conditions = rule["validate"]["deny"]["conditions"]
    return conditions.get("all", []) + conditions.get("any", [])


class CompanyControlSoloPanelContractTest(unittest.TestCase):
    def test_policy_is_enforced_at_admission(self):
        spec = _policy()["spec"]
        self.assertEqual(spec["validationFailureAction"], "Enforce")
        self.assertTrue(spec["admission"])
        self.assertFalse(spec["background"])

    def test_matches_only_the_company_control_configmap(self):
        operations = set()
        for rule in _rules():
            for res in _matched_resources(rule):
                self.assertEqual(res["kinds"], ["ConfigMap"])
                self.assertEqual(res["namespaces"], ["control-nexus"])
                self.assertEqual(res["names"], ["company-control"])
                operations.update(res["operations"])
        # UPDATE es la operacion de admision que cubre los verbos update Y patch
        # (el API server no manda PATCH a los webhooks; enum del CRD Kyverno 1.18).
        # DELETE y CREATE los cubrio el cto el 13-12: borrar por otra via y recrear
        # con otro desired esquivaria una regla de solo UPDATE; el panel (unica SA
        # admitida) lo crea cuando falta (company_control.py:427).
        self.assertEqual(operations, {"UPDATE", "DELETE", "CREATE"})

    def test_only_the_panel_service_account_is_admitted(self):
        for rule in _rules():
            username_checks = [
                c for c in _deny_conditions(rule)
                if "request.userInfo.username" in str(c.get("key", ""))
            ]
            self.assertTrue(username_checks, f"{rule['name']}: sin condicion de identidad")
            for check in username_checks:
                self.assertEqual(check["operator"], "NotEquals")
                self.assertEqual(check["value"], PANEL_SA)
        # Ninguna otra identidad admitida en las condiciones deny.
        for rule in _rules():
            for condition in _deny_conditions(rule):
                value = str(condition.get("value", ""))
                if "system:serviceaccount" in value:
                    self.assertEqual(value, PANEL_SA)

    def test_update_rule_gates_changes_of_the_desired_key(self):
        update_rule = next(
            rule for rule in _rules()
            if "UPDATE" in _matched_resources(rule)[0]["operations"]
        )
        desired_checks = [
            c for c in _deny_conditions(update_rule)
            if "request.object.data.desired" in str(c.get("key", ""))
        ]
        self.assertEqual(len(desired_checks), 1)
        self.assertEqual(desired_checks[0]["operator"], "NotEquals")
        self.assertIn("request.oldObject.data.desired", str(desired_checks[0]["value"]))

    def test_no_exclusions_of_groups_or_service_accounts(self):
        # Si el grupo system:masters (el kubeconfig del host) quedara excluido,
        # el hallazgo de security de SC-7723 seguiria abierto.
        document = yaml.dump(_policy())
        self.assertNotIn("system:masters", document)
        self.assertNotIn("exceptions", _policy()["spec"])
        for rule in _rules():
            self.assertNotIn("exclude", rule)

    def test_no_existing_violations_escape_hatch(self):
        # Kyverno 1.18 defaultea allowExistingViolations a true: para una regla de
        # identidad eso perdonaria la peticion porque el oldObject «ya viola».
        for rule in _rules():
            self.assertIs(rule["validate"]["allowExistingViolations"], False)

    def test_message_names_the_identity_and_the_reason(self):
        for rule in _rules():
            message = rule["validate"]["message"]
            self.assertIn(PANEL_SA, message)
            self.assertIn("INFRA-1736", message)

    def test_create_rule_gates_only_by_identity(self):
        create_rule = next(
            rule for rule in _rules()
            if "CREATE" in _matched_resources(rule)[0]["operations"]
        )
        # CREATE no tiene oldObject: la unica condicion es la identidad.
        for condition in _deny_conditions(create_rule):
            self.assertIn("request.userInfo.username", str(condition.get("key", "")))
            self.assertNotIn("request.object", str(condition))
            self.assertNotIn("request.oldObject", str(condition))

    def test_policy_touches_nothing_else(self):
        self.assertEqual(len(_rules()), 3)

    def test_policy_is_gitops_applied(self):
        self.assertIn("- platform/kyverno/policies.yaml", KUSTOMIZATION)


if __name__ == "__main__":
    unittest.main()
