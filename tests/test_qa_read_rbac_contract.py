"""INFRA-1910: el kubeconfig de qa lee el clúster sin Secrets ni vías de ejecución."""

from pathlib import Path

import yaml

RBAC = Path(__file__).resolve().parent.parent / "platform" / "qa-rbac" / "rbac.yaml"
PROHIBIDOS = {"*", "secrets", "nodes/proxy", "pods/exec", "pods/attach", "pods/portforward"}


def _reglas(nombre):
    docs = yaml.safe_load_all(RBAC.read_text())
    return next(d for d in docs if d["kind"] == "ClusterRole" and d["metadata"]["name"] == nombre)["rules"]


def test_qa_read_solo_lee():
    for regla in _reglas("qa-read"):
        assert set(regla["verbs"]) <= {"get", "list", "watch"}


def test_qa_read_no_concede_secrets_ni_ejecucion():
    for regla in _reglas("qa-read"):
        # Un `*` en apiGroups incluiría el grupo core; uno en resources del core, los secrets.
        assert "*" not in regla["apiGroups"]
        if "" in regla["apiGroups"]:
            assert not PROHIBIDOS & set(regla["resources"])
