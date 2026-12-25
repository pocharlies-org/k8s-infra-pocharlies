"""dgx.app.casa.v1 (DGX-2536): `/casa` y `/api/app/casa*` van tras sso-chain también en
traefik-lan (regla 415, igual que `/alarma` en SC-5366), y `/api/app/casa` está en el control
set del borde (regla 400). `guarda_app` lee la identidad solo del JWT verificado (DGX-807) y
el PUT del mapa solo lo autorizan los mismos emails que la alarma; la superficie de máquina
`/api/casa/*` (HMAC V2) queda fuera, como `/api/alarma*`."""
import pathlib
import unittest

import yaml

from tests.traefik_rules import cadena as _cadena, gana as _gana, rutas as _rutas

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAN = ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host")
EDGE = ("networking/traefik-edge/dgx-dashboard-public.yaml", "edge-dgx-dashboard-public")
DE_CASA = ("192.168.50.23", "100.101.102.103", "10.42.3.4")
SSO = [("dgx-strip-identity-headers", "traefik-lan"), ("sso-chain", "keycloak"), ("dgx-edge-proof", "traefik-lan")]


def _ruta(path, name, priority):
    for doc in yaml.safe_load_all(path.read_text()):
        if doc and doc.get("kind") == "IngressRoute" and doc["metadata"]["name"] == name:
            for route in doc["spec"]["routes"]:
                if route.get("priority") == priority:
                    return route
    raise AssertionError(f"{path.name}: sin ruta {priority} en {name}")


class CasaSSOContract(unittest.TestCase):
    def test_lan_415_casa_tras_sso_y_prueba_de_borde(self):
        path = ROOT / LAN[0]
        route = _ruta(path, LAN[1], 415)
        self.assertIn("Path(`/casa`)", route["match"])
        self.assertIn("PathPrefix(`/api/app/casa`)", route["match"])
        self.assertNotIn("ClientIP(", route["match"], "vale para todos: también LAN/tailnet")
        self.assertEqual([(m["name"], m.get("namespace", "")) for m in route["middlewares"]],
                         [("dgx-strip-identity-headers", "traefik-lan"), ("sso-chain", "keycloak"),
                          ("dgx-edge-proof", "traefik-lan")])

    def test_borde_400_tiene_casa_en_el_control_set(self):
        route = _ruta(ROOT / EDGE[0], EDGE[1], 400)
        self.assertIn("PathPrefix(`/api/app/casa`)", route["match"])
        self.assertNotIn("PathPrefix(`/api/casa`)", route["match"])
        self.assertNotIn("Path(`/api/casa`)", route["match"])

    def test_pagina_y_api_de_casa_ganan_con_sso_en_los_dos_hosts_de_casa(self):
        for fichero, nombre in (LAN, EDGE):
            rutas = _rutas(ROOT, fichero, nombre)
            for ip in DE_CASA:
                for method, path in (("GET", "/casa"), ("GET", "/api/app/casa/planta"),
                                     ("GET", "/api/app/casa/entidades"), ("GET", "/api/app/casa/mapa"),
                                     ("PUT", "/api/app/casa/mapa")):
                    with self.subTest(f"{nombre} {ip} {method} {path}"):
                        ruta = _gana(rutas, "dgx.e-dani.com", ip, method, path)
                        self.assertIsNotNone(ruta)
                        self.assertIn(("sso-chain", "keycloak"), _cadena(ruta))

    def test_la_maquina_api_casa_sigue_abierta_en_lan_y_tras_sso_en_el_borde(self):
        """/api/casa/mapa y /api/casa/entidades (HMAC V2) no tienen regla propia: en LAN caen
        en la 300 (como /api/alarma) y en el borde en la 100 (sso-chain, como /api/alarma)."""
        for method, path in (("GET", "/api/casa/mapa"), ("GET", "/api/casa/entidades")):
            ruta_lan = _gana(_rutas(ROOT, *LAN), "dgx.e-dani.com", DE_CASA[0], method, path)
            self.assertEqual(ruta_lan.get("priority"), 300, f"{method} {path} en LAN")
            self.assertNotIn(("sso-chain", "keycloak"), _cadena(ruta_lan))
            ruta_edge = _gana(_rutas(ROOT, *EDGE), "dgx.e-dani.com", "203.0.113.9", method, path)
            self.assertEqual(ruta_edge.get("priority"), 100, f"{method} {path} en el borde")
            self.assertIn(("sso-chain", "keycloak"), _cadena(ruta_edge))


if __name__ == "__main__":
    unittest.main()
