"""Ayudas compartidas por los contratos de RBAC de runners ARC (INFRA-1407, INFRA-1814).

Leen el YAML sin cluster: un documento por manifiesto y el egreso de una NetworkPolicy por CIDR.
"""

from pathlib import Path

import yaml


def documents(path):
    return [doc for doc in yaml.safe_load_all(Path(path).read_text()) if doc]


def by_kind(path, kind, name=None):
    for doc in documents(path):
        if doc.get("kind") == kind and (name is None or doc["metadata"]["name"] == name):
            return doc
    raise AssertionError(f"{kind} {name} no existe en {path}")


def egress_by_cidr(policy):
    by_cidr = {}
    for rule in policy["spec"]["egress"]:
        ports = {(port["protocol"], port["port"]) for port in rule.get("ports", [])}
        for target in rule["to"]:
            cidr = target["ipBlock"]["cidr"]
            by_cidr.setdefault(cidr, set()).update(ports)
    return by_cidr


def assert_only_kubernetes_api_egress(test, policy, api_endpoints):
    by_cidr = egress_by_cidr(policy)
    test.assertEqual(
        by_cidr,
        {
            # pre-DNAT: la ClusterIP del service `kubernetes`.
            "10.43.0.0/16": {("TCP", 443)},
            # post-DNAT: los endpoints hostNetwork del API server.
            **{cidr: {("TCP", 6443)} for cidr in api_endpoints},
        },
    )
    test.assertNotIn("0.0.0.0/0", by_cidr)
    test.assertNotIn("100.64.0.0/10", by_cidr)
    # El x86 (el :19900 sin auth que motivó la baseline) sigue fuera del pool.
    test.assertNotIn("100.83.56.98/32", by_cidr)
