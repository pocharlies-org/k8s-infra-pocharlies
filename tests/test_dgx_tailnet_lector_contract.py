"""DGX-2754 F7 (arreglo Tailscale): la web por la tailnet lee LiteLLM sin login, sin ser operador.

La web del panel abierta por Tailscale (100.64.0.0/10) entraba por la regla 300, que estampa la
identidad de Dani con X-Dgx-Lan-Operador vacío; el guarda F7 solo cree en el JWT o en la red de
casa y le devolvía 403 en las lecturas protegidas de /api/litellm/* (metrics, uso-perfiles,
spend/usage, model-groups, guardrails, teams/users/budgets/mcp/vector-stores/logs,
background-consumers, openrouter/catalog). El arreglo: una regla 320 propia de la tailnet que,
solo para GET/HEAD bajo /api/litellm/, añade `X-Dgx-Tailnet-Lector: 1` DESPUÉS de vaciar la
identidad (el backend la acepta solo con la prueba de borde y devuelve claims vacíos: no es
operador, no escribe y no es Dani). Un pod no entra: por el ClusterIP no tiene prueba de borde,
y si llama al borde su IP es 10.42.x/10.43.x (la 300 le vacía la cabecera). Plaud, sesiones,
cuentas y las escrituras de LiteLLM siguen pidiendo sso-chain por Tailscale.
"""
from __future__ import annotations

import pathlib
import unittest

from tests.traefik_rules import cadena, gana, rutas

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAN = ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host")
JARVIS = ("networking/traefik-lan/public-panels-lan.yaml", "lan-jarvis-public-host")
HOSTS = ("dgx.e-dani.com", "dgx.lan.e-dani.com")
# DGX-2754 F7 (escrituras): las seis acciones de Governance de /litellm (crear equipo,
# usuario, presupuesto, guardrail y vector store, borrar guardrail) y el resto de escrituras
# de LiteLLM que antes caían en la 300 tienen que ir tras sso-chain también por tailnet: la
# web no manda Bearer y el guarda F7 las rechazaría (403 sin_identidad). Casa sigue en la 445.
ESCRITURAS_LITELLM = [
    ("POST", "/api/litellm/config"), ("POST", "/api/litellm/models"),
    ("PATCH", "/api/litellm/models/gpt-x"), ("DELETE", "/api/litellm/models/gpt-x"),
    ("POST", "/api/litellm/background-consumers/aurora-rca/block"),
    ("POST", "/api/litellm/guardrails"), ("PATCH", "/api/litellm/guardrails/g"),
    ("DELETE", "/api/litellm/guardrails/g"),
    ("POST", "/api/litellm/vector-stores"), ("POST", "/api/litellm/vector_stores"),
    ("POST", "/api/litellm/teams"), ("PATCH", "/api/litellm/teams/t"), ("DELETE", "/api/litellm/teams/t"),
    ("POST", "/api/litellm/users"), ("PATCH", "/api/litellm/users/u"), ("DELETE", "/api/litellm/users/u"),
    ("POST", "/api/litellm/budgets"),
    ("POST", "/api/litellm/keys"), ("PATCH", "/api/litellm/keys/k"), ("DELETE", "/api/litellm/keys/k"),
    ("POST", "/api/litellm/keys/k/block"), ("POST", "/api/litellm/mcp/servers"),
]
TRAS_SSO = [("dgx-strip-identity-headers", "traefik-lan"), ("sso-chain", "keycloak"),
            ("dgx-edge-proof", "traefik-lan")]
TAILNET = "100.101.102.103"
LECTOR = [("dgx-strip-identity-headers", "traefik-lan"),
          ("dgx-lan-identidad-dani", "traefik-lan"),
          ("dgx-tailnet-lector", "traefik-lan"),
          ("dgx-edge-proof", "traefik-lan")]
LECTURAS_PROTEGIDAS = ("/api/litellm/metrics", "/api/litellm/metrics/summary",
                       "/api/litellm/uso-perfiles", "/api/litellm/spend/usage",
                       "/api/litellm/model-groups", "/api/litellm/guardrails",
                       "/api/litellm/teams", "/api/litellm/openrouter/catalog")


class TailnetLector(unittest.TestCase):
    def test_tailnet_lee_litellm_por_la_320_con_lector(self):
        for donde, host in ((LAN, "dgx.e-dani.com"), (LAN, "dgx.lan.e-dani.com"), (JARVIS, "jarvis.e-dani.com")):
            for method in ("GET", "HEAD"):
                for path in LECTURAS_PROTEGIDAS:
                    r = gana(rutas(ROOT, *donde), host, TAILNET, method, path)
                    with self.subTest(f"{host} {method} {path}"):
                        self.assertEqual(r.get("priority"), 320)
                        self.assertEqual(cadena(r), LECTOR)
                        self.assertEqual(r["services"][0]["name"], "dgx-dashboard-ui")

    def test_escrituras_y_keys_config_siguen_tras_sso(self):
        for donde, host in ((LAN, "dgx.e-dani.com"), (LAN, "dgx.lan.e-dani.com"),
                            (JARVIS, "jarvis.e-dani.com")):
            for method, path in ESCRITURAS_LITELLM + [("GET", "/api/litellm/keys"),
                                                      ("GET", "/api/litellm/config")]:
                r = gana(rutas(ROOT, *donde), host, TAILNET, method, path)
                with self.subTest(f"{host} {method} {path}"):
                    self.assertEqual(r.get("priority"), 400)
                    self.assertEqual(cadena(r), TRAS_SSO)
                    self.assertNotIn(("dgx-tailnet-lector", "traefik-lan"), cadena(r))

    def test_plaud_sesiones_y_cuentas_por_tailnet_siguen_tras_sso(self):
        for host in HOSTS:
            for method, path in (("GET", "/api/plaud/status"), ("GET", "/api/plaud/recordings/dp_0"),
                                 ("GET", "/api/claude-sessions/abc/aggregates"),
                                 ("GET", "/api/company/control/cuentas"), ("GET", "/cuentas")):
                r = gana(rutas(ROOT, *LAN), host, TAILNET, method, path)
                with self.subTest(f"{host} {method} {path}"):
                    self.assertIn(("sso-chain", "keycloak"), cadena(r))
                    self.assertNotIn(("dgx-tailnet-lector", "traefik-lan"), cadena(r))

    def test_kiosco_del_almacen_lee_litellm_sin_ser_operador(self):
        """DGX-2754 F7 (UX): el nodo de casa garagepi-almacen llega como 10.42.12.0 (su red de
        pods), no como el x86; /cuentas lee uso-perfiles. Mismo lector que la tailnet, solo
        GET/HEAD de /api/litellm/; escrituras tras sso-chain; no entra en la 445 (no es operador)."""
        for donde, host in ((LAN, "dgx.e-dani.com"), (LAN, "dgx.lan.e-dani.com"), (JARVIS, "jarvis.e-dani.com")):
            for method, path in (("GET", "/api/litellm/uso-perfiles"),
                                 ("GET", "/api/litellm/model-groups"),
                                 ("GET", "/api/litellm/spend/logs")):
                r = gana(rutas(ROOT, *donde), host, "10.42.12.0", method, path)
                with self.subTest(f"{host} {method} {path}"):
                    self.assertEqual(r.get("priority"), 320)
                    self.assertEqual(cadena(r), LECTOR)
            for method, path in (("POST", "/api/litellm/teams"), ("DELETE", "/api/litellm/guardrails/g")):
                r = gana(rutas(ROOT, *donde), host, "10.42.12.0", method, path)
                with self.subTest(f"{host} {method} {path}"):
                    self.assertEqual(r.get("priority"), 400)
                    self.assertEqual(cadena(r), TRAS_SSO)
            r = gana(rutas(ROOT, *donde), host, "10.42.12.0", "GET", "/api/plaud/status")
            self.assertNotIn(("dgx-lan-operador", "traefik-lan"), cadena(r))

    def test_pod_por_el_borde_no_entra_por_la_320(self):
        for host in HOSTS:
            for ip in ("10.42.3.4", "10.43.0.5"):
                r = gana(rutas(ROOT, *LAN), host, ip, "GET", "/api/litellm/metrics/summary")
                with self.subTest(f"{host} {ip}"):
                    self.assertEqual(r.get("priority"), 300)
                    self.assertEqual(cadena(r), [("dgx-lan-identidad-dani", "traefik-lan"),
                                                 ("dgx-edge-proof", "traefik-lan")])
                    self.assertNotIn(("dgx-tailnet-lector", "traefik-lan"), cadena(r))

    def test_casa_y_publico_no_cambian(self):
        for host in HOSTS:
            casa = gana(rutas(ROOT, *LAN), host, "192.168.50.23", "GET", "/api/litellm/metrics/summary")
            self.assertEqual(cadena(casa), [("dgx-lan-operador", "traefik-lan"),
                                            ("dgx-edge-proof", "traefik-lan")])
        # Solo dgx.e-dani.com resuelve público; dgx.lan.e-dani.com no tiene regla 100.
        pub = gana(rutas(ROOT, *LAN), "dgx.e-dani.com", "203.0.113.9", "GET", "/api/litellm/metrics/summary")
        self.assertEqual(pub.get("priority"), 100)
        self.assertIn(("sso-chain", "keycloak"), cadena(pub))

    def test_la_320_es_la_unica_que_pone_el_lector(self):
        marcador = "X-Dgx-Tailnet-Lector"
        for donde in (LAN, JARVIS):
            pone = 0
            for r in rutas(ROOT, *donde):
                nombres = [m["name"] for m in r.get("middlewares", [])]
                if "dgx-tailnet-lector" in nombres:
                    pone += 1
                    self.assertEqual(r.get("priority"), 320)
                    self.assertIn("ClientIP(`100.64.0.0/10`)", r["match"])
                    self.assertIn("PathPrefix(`/api/litellm/`)", r["match"])
                    self.assertIn("Method(`GET`)", r["match"])
                    self.assertIn("Method(`HEAD`)", r["match"])
                    # el lector va después de lo que vacía la identidad, y la prueba al final
                    self.assertLess(nombres.index("dgx-lan-identidad-dani"),
                                    nombres.index("dgx-tailnet-lector"))
                    self.assertEqual(nombres[-1], "dgx-edge-proof")
            self.assertEqual(pone, 1, f"{marcador}: dgx-tailnet-lector debe usarse en una sola regla ({donde[1]})")


if __name__ == "__main__":
    unittest.main()
