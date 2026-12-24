"""DGX-2487: Orca Atlantic en orca.e-dani.com, solo por Tailscale.

  - un solo host, `orca.e-dani.com`, y todas sus reglas exigen ClientIP de la tailnet
    (100.64.0.0/10): ni LAN ni internet alcanzan el servicio;
  - mismos servicios que orca-atlantic.lan.e-dani.com: orca-atlantic:6769 y la fachada
    19920 para /orca/enlace y /orca/sesion, ambos en el ns paseo;
  - sin ruta en traefik-edge y sin external-dns moviendo el DNS público;
  - CoreDNS del clúster pinea el nombre a traefik-lan.
"""
import json
import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUTA = "networking/traefik-lan/orca-atlantic-tailnet.yaml"
HOST = "orca.e-dani.com"
TAILNET = "ClientIP(`100.64.0.0/10`)"


def _docs(ruta):
    return [d for d in yaml.safe_load_all(ruta.read_text(encoding="utf-8")) if d]


class OrcaAtlanticTailnetContract(unittest.TestCase):
    def setUp(self):
        (self.route,) = _docs(ROOT / RUTA)
        self.reglas = self.route["spec"]["routes"]

    def test_ingressroute_de_traefik_lan_sin_clase_ni_borde(self):
        self.assertEqual(self.route["metadata"]["namespace"], "traefik-lan")
        self.assertEqual(self.route["spec"]["entryPoints"], ["websecure"])
        self.assertNotIn("ingressClassName", self.route["spec"])
        self.assertNotIn("kubernetes.io/ingress.class", self.route["metadata"].get("annotations") or {})

    def test_solo_la_tailnet_llega_al_host(self):
        for regla in self.reglas:
            self.assertIn(f"Host(`{HOST}`)", regla["match"])
            self.assertIn(TAILNET, regla["match"])
            clientes = re.findall(r"ClientIP\(`([^`]+)`\)", regla["match"])
            self.assertEqual(clientes, ["100.64.0.0/10"], regla["match"])
            self.assertNotIn("192.168.50.0/24", regla["match"])
            self.assertNotIn("10.42.0.0/16", regla["match"])

    def test_mismos_servicios_que_la_web_de_orca_atlantic(self):
        por_prioridad = {r["priority"]: r for r in self.reglas}
        self.assertEqual(
            por_prioridad[50]["services"],
            [{"name": "orca-atlantic", "namespace": "paseo", "port": 6769}],
        )
        self.assertEqual(
            por_prioridad[100]["services"],
            [{"name": "orca-atlantic-fachada", "namespace": "paseo", "port": 19920}],
        )
        self.assertIn("PathPrefix(`/orca/enlace`)", por_prioridad[100]["match"])
        self.assertIn("PathPrefix(`/orca/sesion`)", por_prioridad[100]["match"])

    def test_certificado_de_la_casa_y_sin_external_dns(self):
        self.assertEqual(self.route["spec"]["tls"], {"store": {"name": "default", "namespace": "traefik-lan"}})
        self.assertEqual(
            self.route["metadata"]["annotations"],
            {"external-dns.alpha.kubernetes.io/exclude": "true"},
        )

    def test_el_fichero_entra_por_el_kustomization(self):
        resources = yaml.safe_load((ROOT / "kustomization.yaml").read_text(encoding="utf-8"))["resources"]
        self.assertIn(RUTA, resources)

    def test_coredns_pinea_el_host_a_traefik_lan(self):
        docs = _docs(ROOT / "networking/dns/coredns-custom.yaml")
        bloque = docs[0]["data"]["edani-public-lan.server"]
        self.assertIn(
            f"rewrite name exact {HOST} traefik-lan.traefik-lan.svc.cluster.local",
            bloque,
        )


class OrcaAtlanticNoSePublicaEnInternet(unittest.TestCase):
    def test_traefik_edge_no_tiene_el_host_ni_el_servicio(self):
        vistos = 0
        for ruta in sorted((ROOT / "networking" / "traefik-edge").glob("*.yaml")):
            for doc in _docs(ruta):
                vistos += 1
                texto = json.dumps(doc)
                self.assertNotIn(HOST, texto, ruta)
                self.assertIsNone(re.search(r'"name": "orca-atlantic(-fachada)?"', texto), ruta)
        self.assertGreater(vistos, 0, "el barrido no encontró nada: el glob se rompió")

    def test_el_allowlist_del_borde_no_incluye_el_ns_paseo(self):
        values = yaml.safe_load((ROOT / "networking/traefik-edge/values.yaml").read_text(encoding="utf-8"))
        for proveedor in ("kubernetesCRD", "kubernetesIngress"):
            allowlist = values["providers"][proveedor]["namespaces"]
            self.assertTrue(allowlist, proveedor)
            self.assertNotIn("paseo", allowlist, proveedor)


if __name__ == "__main__":
    unittest.main()
