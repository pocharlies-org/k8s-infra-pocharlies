"""DGX-2739: rutas Traefik de /v1 hacia dgx-api (edge y LAN), espejo del acceso del panel.

Fija prioridades y espejo sin abrir ni cerrar accesos:
- Edge 310: Host(dgx.e-dani.com) && PathPrefix(/v1) → strip + sso-chain + edge-proof → dgx-api:9002.
- LAN red de casa (mismos ClientIP que la 445) 446 > 445 → dgx-lan-operador + edge-proof →
  dgx-api:9002 (espeja el trato de /api/identidad por la 445, DGX-1896: operador de casa).
- LAN /v1/identidad (tailnet/pods/fuera de casa) 435 → strip + sso-chain + edge-proof → dgx-api.
- LAN resto de /v1 315 > 300 → strip + dgx-lan-identidad-dani + edge-proof → dgx-api.
- LAN fuera de casa 305 → strip + sso-chain + edge-proof → dgx-api.
- /healthz no se publica; las reglas del panel que ya existían no cambian (430 y 445 intactas).
"""
from __future__ import annotations

import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAN = ROOT / "networking/traefik-lan/dgx-public-host-lan.yaml"
EDGE = ROOT / "networking/traefik-edge/dgx-dashboard-public.yaml"
LAN_IR = "lan-dgx-dashboard-public-host"
EDGE_IR = "edge-dgx-dashboard-public"
CASA = ("ClientIP(`192.168.50.0/24`)", "ClientIP(`10.42.0.0/32`)", "ClientIP(`10.42.0.1/32`)")


def _routes(path, name):
    for d in yaml.safe_load_all(path.read_text()):
        if d and d.get("kind") == "IngressRoute" and d["metadata"]["name"] == name:
            return d["spec"]["routes"]
    raise AssertionError(f"IngressRoute {name} no encontrada en {path.name}")


def _v1(routes):
    return [r for r in routes if "/v1" in r["match"]]


def _mws(rule):
    return [(m["name"], m["namespace"]) for m in rule.get("middlewares", [])]


def _svc(rule):
    return [(s["name"], s.get("namespace"), s["port"]) for s in rule.get("services", [])]


DGX_API = [("dgx-api", "control-nexus", 9002)]


class DgxV1RoutesContract(unittest.TestCase):
    def test_edge_v1_tras_sso_y_prueba_de_borde(self):
        rs = _v1(_routes(EDGE, EDGE_IR))
        self.assertEqual(len(rs), 1)
        r = rs[0]
        self.assertIn("Host(`dgx.e-dani.com`) && PathPrefix(`/v1`)", r["match"])
        self.assertEqual(r["priority"], 310)
        self.assertEqual(_mws(r), [("dgx-strip-identity-headers", "traefik-edge"),
                                   ("sso-chain", "keycloak"), ("dgx-edge-proof", "traefik-edge")])
        self.assertEqual(_svc(r), DGX_API)
        self.assertNotIn("/healthz", r["match"])

    def test_lan_casa_446_gana_a_445_y_espeja_el_operador_de_casa(self):
        routes = _routes(LAN, LAN_IR)
        casa = [r for r in _v1(routes) if all(ip in r["match"] for ip in CASA)]
        self.assertEqual(len(casa), 1)
        r = casa[0]
        self.assertEqual(r["priority"], 446)
        self.assertIn("PathPrefix(`/v1`)", r["match"])
        self.assertEqual(_mws(r), [("dgx-lan-operador", "traefik-lan"),
                                   ("dgx-edge-proof", "traefik-lan")])
        self.assertEqual(_svc(r), DGX_API)
        previas = [x for x in routes if x is not r and all(ip in x["match"] for ip in CASA)
                   and "/v1" not in x["match"]]
        self.assertEqual([x["priority"] for x in previas], [445],
                         "la 445 (panel en casa) sigue intacta y con prioridad menor que 446")

    def test_lan_identidad_y_resto_de_v1(self):
        routes = _routes(LAN, LAN_IR)
        ident = [r for r in _v1(routes) if r["priority"] == 435]
        self.assertEqual(len(ident), 1)
        r = ident[0]
        self.assertIn("Path(`/v1/identidad`)", r["match"])
        self.assertNotIn("ClientIP", r["match"])
        self.assertEqual(_mws(r), [("dgx-strip-identity-headers", "traefik-lan"),
                                   ("sso-chain", "keycloak"), ("dgx-edge-proof", "traefik-lan")])
        self.assertEqual(_svc(r), DGX_API)

        lan = [r for r in _v1(routes) if r["priority"] == 315]
        self.assertEqual(len(lan), 1)
        self.assertIn("PathPrefix(`/v1`)", lan[0]["match"])
        self.assertGreater(lan[0]["priority"], 300, "debe ganar a la regla genérica 300 del panel")
        self.assertEqual(_mws(lan[0]), [("dgx-strip-identity-headers", "traefik-lan"),
                                        ("dgx-lan-identidad-dani", "traefik-lan"),
                                        ("dgx-edge-proof", "traefik-lan")])
        self.assertEqual(_svc(lan[0]), DGX_API)

        pub = [r for r in _v1(routes) if r["priority"] == 305]
        self.assertEqual(len(pub), 1)
        self.assertIn("Host(`dgx.e-dani.com`) && PathPrefix(`/v1`)", pub[0]["match"])
        self.assertEqual(_mws(pub[0]), [("dgx-strip-identity-headers", "traefik-lan"),
                                        ("sso-chain", "keycloak"), ("dgx-edge-proof", "traefik-lan")])
        self.assertEqual(_svc(pub[0]), DGX_API)

    def test_panel_sin_cambios_de_destino(self):
        lan = _routes(LAN, LAN_IR)
        ident = [r for r in lan if r["priority"] == 430]
        self.assertEqual(len(ident), 1)
        self.assertIn("Path(`/api/identidad`)", ident[0]["match"])
        self.assertEqual(_svc(ident[0]), [("dgx-dashboard-ui", "control-nexus", 80)])
        self.assertFalse([r for r in lan if "/api/" in r["match"] and "dgx-api" in r["match"]])
        edge = _routes(EDGE, EDGE_IR)
        self.assertFalse([r for r in edge if "/api/" in r["match"] and "dgx-api" in r["match"]])


if __name__ == "__main__":
    unittest.main()
