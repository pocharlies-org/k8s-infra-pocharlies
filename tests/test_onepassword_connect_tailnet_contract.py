"""INFRA-2494: API de 1Password Connect (8080) publicada en la tailnet por HTTPS.

Contrato de platform/onepassword-connect/tailnet.yaml y de lo que la hace
segura:

  - proxy tailscale serve propio (no toca ni reinicia el Deployment de
    Connect, no cambia ESO ni los tokens), en modo userspace sin TUN,
    NET_ADMIN ni privileged;
  - HTTPS en TCP/443 con ${TS_CERT_DOMAIN} (Let's Encrypt de Tailscale) y
    proxy solo a onepassword-connect:8080; sin Funnel y sin 8081;
  - el dispositivo se une con la auth key tag:k8s del item 1Password
    `tailscale-operator` y se re-etiqueta a tag:onepassword-connect (ACL solo
    para tag:muse, ver runbook);
  - el estado de tailscale persiste en un PVC para no volver a tag:k8s.
"""
import json
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUTA = "platform/onepassword-connect/tailnet.yaml"
URL = "https://onepassword-connect.taile0ad27.ts.net"


def _docs():
    return [d for d in yaml.safe_load_all((ROOT / RUTA).read_text(encoding="utf-8")) if d]


class OnePasswordConnectTailnetContract(unittest.TestCase):
    def setUp(self):
        self.docs = _docs()
        self.es = next(d for d in self.docs if d["kind"] == "ExternalSecret")
        self.cm = next(d for d in self.docs if d["kind"] == "ConfigMap")
        self.pvc = next(d for d in self.docs if d["kind"] == "PersistentVolumeClaim")
        self.dep = next(d for d in self.docs if d["kind"] == "Deployment")
        self.pod = self.dep["spec"]["template"]["spec"]
        self.container = self.pod["containers"][0]
        self.env = {e["name"]: e for e in self.container["env"]}
        self.serve = json.loads(self.cm["data"]["serve.json"])

    def test_en_el_namespace_de_connect_y_en_la_kustomizacion(self):
        for d in (self.es, self.cm, self.pvc, self.dep):
            self.assertEqual(d["metadata"]["namespace"], "onepassword-connect")
        kust = yaml.safe_load((ROOT / "platform/onepassword-connect/kustomization.yaml").read_text())
        self.assertIn("tailnet.yaml", kust["resources"])

    def test_no_toca_connect_ni_eso(self):
        # Connect sigue con sus dos contenedores y sin nada del proxy; el proxy
        # es un Deployment aparte (Recreate, réplica única).
        connect = [d for d in yaml.safe_load_all((ROOT / "platform/onepassword-connect/connect.yaml").read_text()) if d]
        dep = next(d for d in connect if d["kind"] == "Deployment")
        self.assertEqual([c["name"] for c in dep["spec"]["template"]["spec"]["containers"]],
                         ["connect-api", "connect-sync"])
        self.assertNotEqual(self.dep["metadata"]["name"], dep["metadata"]["name"])
        self.assertEqual(self.dep["spec"]["replicas"], 1)
        self.assertEqual(self.dep["spec"]["strategy"], {"type": "Recreate"})

    def test_serve_solo_https_443_a_la_api_8080_sin_funnel_ni_8081(self):
        self.assertEqual(self.serve["TCP"], {"443": {"HTTPS": True}})
        self.assertNotIn("AllowFunnel", self.serve)
        self.assertEqual(list(self.serve["Web"]), ["${TS_CERT_DOMAIN}:443"])
        self.assertEqual(
            self.serve["Web"]["${TS_CERT_DOMAIN}:443"],
            {"Handlers": {"/": {"Proxy": "http://onepassword-connect.onepassword-connect.svc.cluster.local:8080"}}},
        )
        self.assertNotIn("8081", json.dumps(self.serve))
        self.assertNotIn("AllowFunnel", json.dumps(self.serve))
        self.assertEqual(self.container.get("ports"), None)

    def test_tailscale_en_usuarios_sin_privilegios(self):
        self.assertTrue(self.env["TS_USERSPACE"]["value"] == "true")
        self.assertEqual(self.env["TS_ACCEPT_DNS"]["value"], "false")
        self.assertEqual(self.env["TS_HOSTNAME"]["value"], "onepassword-connect")
        self.assertEqual(self.env["TS_STATE_DIR"]["value"], "/var/lib/tailscale")
        self.assertEqual(self.env["TS_SERVE_CONFIG"]["value"], "/config/serve.json")
        self.assertEqual(self.env["TS_KUBE_SECRET"]["value"], "")
        self.assertFalse(self.pod["automountServiceAccountToken"])
        self.assertNotIn("hostNetwork", self.pod)
        for v in self.pod.get("volumes", []):
            self.assertNotIn("hostPath", v)
        sc = self.container["securityContext"]
        self.assertFalse(sc.get("privileged", False))
        self.assertFalse(sc.get("allowPrivilegeEscalation", False))
        self.assertEqual(sc["capabilities"]["drop"], ["ALL"])
        self.assertNotIn("add", sc["capabilities"])

    def test_imagen_fijada_y_limites(self):
        image = self.container["image"]
        self.assertTrue(image.startswith("tailscale/tailscale:v1.104.7@sha256:"), image)
        self.assertNotIn(":latest", image)
        limits = self.container["resources"]["limits"]
        self.assertIn("memory", limits)
        self.assertIn("cpu", limits)

    def test_auth_key_por_externalsecret_connect(self):
        self.assertEqual(self.es["spec"]["secretStoreRef"],
                         {"kind": "ClusterSecretStore", "name": "onepassword-connect"})
        self.assertEqual(self.es["spec"]["refreshPolicy"], "OnChange")
        self.assertEqual(self.es["spec"]["target"]["name"], "onepassword-connect-tailnet-auth")
        data = self.es["spec"]["data"]
        self.assertEqual([d["secretKey"] for d in data], ["TS_AUTHKEY"])
        self.assertEqual(data[0]["remoteRef"], {"key": "tailscale-operator", "property": "authkey"})
        ref = self.env["TS_AUTHKEY"]["valueFrom"]["secretKeyRef"]
        self.assertEqual((ref["name"], ref["key"]), ("onepassword-connect-tailnet-auth", "TS_AUTHKEY"))

    def test_estado_persistente_para_no_volver_a_tag_k8s(self):
        self.assertEqual(self.pvc["spec"]["storageClassName"], "longhorn")
        self.assertIn("Prune=false", self.pvc["metadata"]["annotations"]["argocd.argoproj.io/sync-options"])
        volumes = {v["name"]: v for v in self.pod["volumes"]}
        self.assertEqual(volumes["state"]["persistentVolumeClaim"]["claimName"],
                         self.pvc["metadata"]["name"])
        mount = next(m for m in self.container["volumeMounts"] if m["name"] == "state")
        self.assertEqual(mount["mountPath"], "/var/lib/tailscale")
        serve = next(m for m in self.container["volumeMounts"] if m["name"] == "serve")
        self.assertEqual((serve["mountPath"], serve.get("readOnly")), ("/config", True))

    def test_runbook_documenta_url_acl_y_reetiquetado(self):
        doc = (ROOT / "docs/runbook-1password-connect.md").read_text(encoding="utf-8")
        self.assertIn(URL, doc)
        self.assertIn('"src": ["tag:muse"], "dst": ["tag:onepassword-connect"], "ip": ["tcp:443"]', doc)
        self.assertIn("ts_device_tag.py onepassword-connect tag:onepassword-connect", doc)
        self.assertIn("/v1/vaults", doc)
        script = (ROOT / "scripts/ts_device_tag.py").read_text(encoding="utf-8")
        self.assertIn("/device/{dev['id']}/tags", script)


if __name__ == "__main__":
    unittest.main()
