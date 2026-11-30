"""dgx.app.pagos.v1 (aditivo 04-10-2026): el ClusterSecretStore kubernetes que da a Hermes los
secretos HMAC del dashboard de pagos, y su RBAC mínimo.

El plugin `confirmar-pago` (k8s-openclaw-qwen36-pocharlies) firma sus rutas de máquina con TRES
secretos que viven en `control-nexus`, generados in-cluster por el ESO del dashboard (nunca por
1Password):

  - `dgx-dashboard-pagos` (general)   → GET /esperar y POST /resultado
  - `dgx-dashboard-pagos-decision`    → SOLO POST /decision (veredicto del architect sobre
    dgx-infra#961: la secretaria, que recibe el general por pago-alerta, no puede autoaprobarse)
  - `dgx-dashboard-alertas-hermes`    → POST /api/alertas (DGX-1628: la alerta urgente de Hermes)
  - `dgx-dashboard-alertas-notificaciones` → POST /api/alertas con la clase `notificaciones`
    (DGX-1999: el dispatch de notificaciones de chats, que vive en el ns `whatsapp-mcp`)

Este test fija el alcance, que es lo que hace segura la apertura: `get` exacto y nada más, esos
nombres y ningún otro Secret, una sola identidad (la SA del store) y que SOLO los ns `hermes` y
`whatsapp-mcp` puedan nombrar el store (whatsapp-mcp solo consume el secreto de notificaciones).
Un `list`/`watch`, un resourceNames suelto, una segunda SA vinculada o un store sin `conditions`
son escándalo.
"""
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
STORE = ROOT / "platform" / "external-secrets" / "cluster-secret-store-control-nexus-pagos.yaml"
KUSTOMIZATION = ROOT / "kustomization.yaml"

SA = "eso-control-nexus-pagos-reader"
SECRETS = ["dgx-dashboard-pagos", "dgx-dashboard-pagos-decision", "dgx-dashboard-alertas-hermes",
           "dgx-dashboard-alertas-notificaciones"]


def _docs():
    return [d for d in yaml.safe_load_all(STORE.read_text()) if d]


def _kind(kind):
    return [d for d in _docs() if d["kind"] == kind]


class PagosHermesReaderContract(unittest.TestCase):
    def test_store_kubernetes_lee_de_control_nexus_como_sa_de_hermes(self):
        (store,) = _kind("ClusterSecretStore")
        self.assertEqual(store["metadata"]["name"], "kubernetes-control-nexus-pagos")
        self.assertEqual(store["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"], "-4")
        k = store["spec"]["provider"]["kubernetes"]
        self.assertEqual(k["auth"]["serviceAccount"], {"name": SA, "namespace": "hermes"})
        self.assertEqual(k["remoteNamespace"], "control-nexus")
        self.assertEqual(k["server"]["url"], "kubernetes.default")
        self.assertEqual(k["server"]["caProvider"], {"type": "ConfigMap", "name": "kube-root-ca.crt",
                                                     "namespace": "control-nexus", "key": "ca.crt"})

    def test_el_store_solo_lo_pueden_nombrar_los_ns_listados(self):
        """Condición 3 de security en DGX-1628 (comentario 54304): un ClusterSecretStore sin
        `conditions` lo puede nombrar un ExternalSecret de cualquier namespace. Desde DGX-1999
        entran dos: `hermes` y `whatsapp-mcp` (el dispatch de notificaciones de chats)."""
        (store,) = _kind("ClusterSecretStore")
        self.assertEqual(store["spec"]["conditions"], [{"namespaces": ["hermes", "whatsapp-mcp"]}])

    def test_role_solo_get_sobre_los_cuatro_secretos_y_nada_mas(self):
        (role,) = _kind("Role")
        self.assertEqual(role["metadata"]["namespace"], "control-nexus")
        secretos = [r for r in role["rules"] if r.get("resources") == ["secrets"]]
        self.assertEqual(len(secretos), 1)
        (regla,) = secretos
        self.assertEqual(regla["verbs"], ["get"])                       # ni list, ni watch, ni create
        self.assertEqual(sorted(regla["resourceNames"]), sorted(SECRETS))  # solo estos
        self.assertEqual(regla["apiGroups"], [""])
        demas = [r for r in role["rules"] if r.get("resources") != ["secrets"]]
        self.assertEqual([(r["apiGroups"], r["resources"], r["verbs"]) for r in demas],
                         [(["authorization.k8s.io"], ["selfsubjectrulesreviews"], ["create"])])  # validación del store

    def test_una_sola_identidad_y_un_solo_vinculo(self):
        (sa,) = _kind("ServiceAccount")
        self.assertEqual((sa["metadata"]["name"], sa["metadata"]["namespace"]), (SA, "hermes"))
        (binding,) = _kind("RoleBinding")
        self.assertEqual(binding["metadata"]["namespace"], "control-nexus")
        self.assertEqual(binding["roleRef"]["name"], SA)
        self.assertEqual(binding["subjects"], [{"kind": "ServiceAccount", "name": SA,
                                                "namespace": "hermes"}])  # la del store y ninguna otra

    def test_el_fichero_entra_por_el_kustomization(self):
        rel = "platform/external-secrets/cluster-secret-store-control-nexus-pagos.yaml"
        resources = yaml.safe_load(KUSTOMIZATION.read_text())["resources"]
        self.assertIn(rel, resources)


if __name__ == "__main__":
    unittest.main()


def test_sa_y_rbac_van_antes_que_el_store_en_las_oleadas_de_argocd():
    """04-10-2026: el store en -4 y su SA/RBAC sin oleada dejaron k8s-infra parado en fcb3e512 (ArgoCD esperaba
    un store sano que no podía estarlo sin su SA). La SA, el Role y el RoleBinding van en una oleada anterior."""
    import yaml
    from pathlib import Path
    ruta = Path(__file__).resolve().parents[1] / "platform/external-secrets/cluster-secret-store-control-nexus-pagos.yaml"
    docs = [d for d in yaml.safe_load_all(ruta.read_text()) if d]
    ola = lambda d: int((d["metadata"].get("annotations") or {}).get("argocd.argoproj.io/sync-wave", "0"))  # noqa: E731
    store = next(d for d in docs if d["kind"] == "ClusterSecretStore")
    for kind in ("ServiceAccount", "Role", "RoleBinding"):
        d = next(x for x in docs if x["kind"] == kind)
        assert ola(d) < ola(store), f"{kind} en oleada {ola(d)} no va antes que el store ({ola(store)})"
