"""INFRA-2395 (SYN-84): long-poll del buzón Muse (GET /muse-inbox/wait) solo por la tailnet.

Atribución: security, INFRA-2477 comentario 85535, 31-12-2026: FAVORABLE CON
CONDICIONES. Es el primer dictamen del ticket y no ratifica condiciones
escritas por otros en su nombre; la ruta se fusionó antes del dictamen
(k8s-infra-pocharlies #834, 806ad0b87).

Este contrato fija las condiciones de 85535 que viven en k8s-infra-pocharlies,
más los detalles locales del manifiesto:

  - una sola IngressRoute en traefik-lan, entrypoint websecure, sin clase de
    ingreso del borde;
  - un solo Host, y la regla es exacta: Host + Method(GET) + Path(/muse-inbox/wait)
    + ClientIP de la tailnet (100.64.0.0/10 o el CIDR de pods 10.42.0.0/16 por
    el que el router de subred SNATea el tráfico de la tailnet, igual que
    orca-atlantic-tailnet.yaml): alcance real aceptado por 85535 para este
    contenido y no como precedente -- nada de prefijo, nada de LAN ni de
    internet;
  - middlewares en el ingress: Cache-Control: no-store (sin CORS abierto, como
    detalle local), rate limit por origen y tope de peticiones en vuelo;
  - destino synapse-muse-mcp.synapse:3030;
  - NetworkPolicy que solo admite a traefik-lan hacia ese pod y puerto.
"""
import json
import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUTA = "networking/traefik-lan/muse-inbox-lan.yaml"
HOST = "muse-inbox.lan.e-dani.com"
MATCH = (
    f"Host(`{HOST}`) && Method(`GET`) && "
    "Path(`/muse-inbox/wait`) && "
    "(ClientIP(`100.64.0.0/10`) || ClientIP(`10.42.0.0/16`))"
)


def _docs():
    return [
        d
        for d in yaml.safe_load_all((ROOT / RUTA).read_text(encoding="utf-8"))
        if d
    ]


class MuseInboxLanRouteContract(unittest.TestCase):
    def setUp(self):
        self.docs = _docs()
        self.route = next(d for d in self.docs if d["kind"] == "IngressRoute")
        self.middlewares = {
            d["metadata"]["name"]: d for d in self.docs if d["kind"] == "Middleware"
        }
        self.netpol = next(d for d in self.docs if d["kind"] == "NetworkPolicy")
        (self.regla,) = self.route["spec"]["routes"]

    def test_ingressroute_en_traefik_lan_sin_borde(self):
        self.assertEqual(self.route["metadata"]["namespace"], "traefik-lan")
        self.assertEqual(self.route["spec"]["entryPoints"], ["websecure"])
        self.assertNotIn("ingressClassName", self.route["spec"])
        self.assertNotIn(
            "kubernetes.io/ingress.class",
            self.route["metadata"].get("annotations") or {},
        )

    def test_regla_exacta_y_solo_tailnet(self):
        self.assertEqual(self.regla["match"], MATCH)
        self.assertNotIn("PathPrefix", self.regla["match"])
        self.assertEqual(
            re.findall(r"ClientIP\(`([^`]+)`\)", self.regla["match"]),
            ["100.64.0.0/10", "10.42.0.0/16"],
        )
        self.assertNotIn("192.168.", self.regla["match"])
        self.assertNotIn("10.43.", self.regla["match"])

    def test_al_servicio_mcp_de_synapse(self):
        self.assertEqual(
            self.regla["services"],
            [{"name": "synapse-muse-mcp", "namespace": "synapse", "port": 3030}],
        )

    def test_certificado_de_la_casa(self):
        self.assertEqual(
            self.route["spec"]["tls"],
            {"store": {"name": "default", "namespace": "traefik-lan"}},
        )

    def test_middlewares_de_seguridad(self):
        usados = self.regla["middlewares"]
        self.assertTrue(usados)
        for item in usados:
            self.assertEqual(item["namespace"], "traefik-lan")
            self.assertIn(item["name"], self.middlewares)
        self.assertEqual(
            {item["name"] for item in usados},
            {
                "muse-inbox-wait-headers",
                "muse-inbox-wait-ratelimit",
                "muse-inbox-wait-inflight",
            },
        )

        headers = self.middlewares["muse-inbox-wait-headers"]["spec"]["headers"]
        self.assertEqual(
            headers.get("customResponseHeaders"), {"Cache-Control": "no-store"}
        )
        self.assertNotIn("accessControlAllowOriginList", headers)
        self.assertNotIn("accessControlAllowOriginListRegex", headers)

        ratelimit = self.middlewares["muse-inbox-wait-ratelimit"]["spec"]["rateLimit"]
        self.assertEqual(ratelimit["average"], 30)
        self.assertEqual(str(ratelimit["period"]), "1m")
        self.assertEqual(ratelimit["burst"], 2)
        # Sin sourceCriterion: Traefik agrupa por IP remota (por origen).
        self.assertNotIn("sourceCriterion", ratelimit)

        inflight = self.middlewares["muse-inbox-wait-inflight"]["spec"]["inFlightReq"]
        self.assertEqual(inflight["amount"], 4)
        self.assertEqual(inflight["sourceCriterion"], {"requestHost": True})

    def test_networkpolicy_solo_traefik_lan_al_3030(self):
        self.assertEqual(self.netpol["metadata"]["namespace"], "synapse")
        self.assertEqual(
            self.netpol["spec"]["podSelector"],
            {"matchLabels": {"app.kubernetes.io/name": "synapse-muse-mcp"}},
        )
        self.assertEqual(self.netpol["spec"]["policyTypes"], ["Ingress"])
        (ingress,) = self.netpol["spec"]["ingress"]
        self.assertEqual(
            ingress["from"],
            [
                {
                    "namespaceSelector": {
                        "matchLabels": {"kubernetes.io/metadata.name": "traefik-lan"}
                    },
                    "podSelector": {
                        "matchLabels": {
                            "app.kubernetes.io/name": "traefik",
                            "app.kubernetes.io/instance": "traefik-lan-traefik-lan",
                        }
                    },
                }
            ],
        )
        self.assertEqual(ingress["ports"], [{"protocol": "TCP", "port": 3030}])

    def test_entra_por_kustomization(self):
        resources = yaml.safe_load(
            (ROOT / "kustomization.yaml").read_text(encoding="utf-8")
        )["resources"]
        self.assertIn(RUTA, resources)

    def test_cabecera_cita_el_dictamen_85535(self):
        lineas = (
            (ROOT / RUTA).read_text(encoding="utf-8").splitlines()[:30]
        )
        cabecera = " ".join(
            ln.lstrip("#").strip() for ln in lineas if ln.startswith("#")
        )
        cabecera = " ".join(cabecera.split())
        self.assertIn(
            "security, INFRA-2477 comentario 85535, 31-12-2026", cabecera
        )
        self.assertIn("FAVORABLE CON CONDICIONES", cabecera)
        # Primer dictamen y posterior a la fusión: no se atribuye a security
        # lo que escribieron otros en su nombre.
        self.assertIn("primer dictamen", cabecera)
        self.assertIn("se fusionó antes del dictamen", cabecera)
        self.assertNotIn("Security dio dictamen FAVORABLE con condiciones", cabecera)
        # Condiciones abiertas de 85535 y alcance real aceptado.
        self.assertIn("10.42.0.0/16", cabecera)
        self.assertIn("pool de 4", cabecera)
        self.assertIn("no como precedente", cabecera)
        self.assertIn("NetworkPolicy", cabecera)


class MuseInboxNoSePublicaNiSeResuelveMal(unittest.TestCase):
    def test_traefik_edge_no_sirve_el_host(self):
        vistos = 0
        for ruta in sorted((ROOT / "networking" / "traefik-edge").glob("*.yaml")):
            for doc in yaml.safe_load_all(ruta.read_text(encoding="utf-8")):
                if not doc:
                    continue
                vistos += 1
                self.assertNotIn(HOST, json.dumps(doc), ruta)
        self.assertGreater(vistos, 0, "el barrido no encontró nada: el glob se rompió")

    def test_coredns_lo_fija_a_traefik_lan_y_la_sonda_lo_cubre(self):
        coredns = yaml.safe_load(
            (ROOT / "networking/dns/coredns-custom.yaml").read_text(encoding="utf-8")
        )
        self.assertIn(
            f"rewrite name exact {HOST} traefik-lan.traefik-lan.svc.cluster.local",
            coredns["data"]["edani-public-lan.server"],
        )
        watch = next(
            d
            for d in yaml.safe_load_all(
                (ROOT / "networking/dns/edani-dns-divergence-watch.yaml").read_text(
                    encoding="utf-8"
                )
            )
            if d and d.get("kind") == "ConfigMap"
        )
        names = {
            ln.strip()
            for ln in watch["data"]["names.txt"].splitlines()
            if ln.strip()
        }
        self.assertIn(HOST, names)


if __name__ == "__main__":
    unittest.main()
