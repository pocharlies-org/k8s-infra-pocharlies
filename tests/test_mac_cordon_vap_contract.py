"""DGX-2300: contract of the VAP dgx-dashboard-solo-cordon (platform/mac/vap-cordon-panel.yaml).

The dashboard SA may patch the three Mac nodes (dgx-infra RBAC by resourceNames) only to cordon/uncordon them.
This pins the shape that must not drift: fail closed, Deny, UPDATE of core/v1 nodes, scoped to that SA, and every
Node field other than spec.unschedulable frozen (labels, annotations, ownerReferences, finalizers, taints and the
rest of spec). Behaviour is proven live with `--dry-run=server --as=system:serviceaccount:control-nexus:dgx-dashboard`.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILE = ROOT / "platform" / "mac" / "vap-cordon-panel.yaml"
SA = "system:serviceaccount:control-nexus:dgx-dashboard"


def docs():
    return {d["kind"]: d for d in yaml.safe_load_all(FILE.read_text()) if d}


class TestMacCordonVapContract(unittest.TestCase):
    def test_in_kustomization(self):
        self.assertIn("platform/mac/vap-cordon-panel.yaml", (ROOT / "kustomization.yaml").read_text())

    def test_fail_closed_deny_and_scope(self):
        d = docs()
        vap, bind = d["ValidatingAdmissionPolicy"], d["ValidatingAdmissionPolicyBinding"]
        self.assertEqual(vap["spec"]["failurePolicy"], "Fail")
        self.assertEqual(bind["spec"]["validationActions"], ["Deny"])
        self.assertEqual(bind["spec"]["policyName"], vap["metadata"]["name"])
        self.assertNotIn("matchResources", bind["spec"])
        (regla,) = vap["spec"]["matchConstraints"]["resourceRules"]
        self.assertEqual((regla["apiGroups"], regla["resources"], regla["operations"]), ([""], ["nodes"], ["UPDATE"]))
        (cond,) = vap["spec"]["matchConditions"]
        self.assertEqual(cond["expression"], f"request.userInfo.username == '{SA}'")

    def test_every_field_but_unschedulable_is_frozen(self):
        texto = " ".join(v["expression"] for v in docs()["ValidatingAdmissionPolicy"]["spec"]["validations"])
        for campo in ("metadata.labels", "metadata.annotations", "metadata.ownerReferences", "metadata.finalizers",
                      "spec.taints", "spec.podCIDR", "spec.podCIDRs", "spec.providerID", "spec.configSource",
                      "spec.externalID"):
            self.assertIn(f"object.{campo} == oldObject.{campo}", texto, campo)
        self.assertNotIn("unschedulable", texto)


if __name__ == "__main__":
    unittest.main()
