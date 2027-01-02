"""DGX-1896 (Dani, 30-12: «si estoy en LAN no pide login… EN LAN ERES OPERADOR Y PUNTO»).

Desde la red de casa (192.168.50.0/24 y el propio x86, que por ser nodo sale con 10.42.0.0 o 10.42.0.1) todo el panel
entra sin sso-chain y con X-Dgx-Lan-Operador, que el backend acepta para autorizar. Tailnet, pods e internet no la
llevan nunca: toda otra ruta al panel la vacía.
"""
import pathlib
import unittest

import yaml

from tests.test_dgx_lan_sso_secretaria_escrituras_contract import (
    ESCALAR, ESCRITURAS, LECTURAS_ABIERTAS, SECRETARIA)
from tests.test_jarvis_host_sso_parity_dgx_contract import CONTROL_SET
from tests.traefik_rules import cadena, gana, rutas

ROOT = pathlib.Path(__file__).resolve().parents[1]
DGX = ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host")
JARVIS = ("networking/traefik-lan/public-panels-lan.yaml", "lan-jarvis-public-host")
HOSTS = ((DGX, "dgx.e-dani.com"), (DGX, "dgx.lan.e-dani.com"), (JARVIS, "jarvis.e-dani.com"))
LAN = ("192.168.50.23", "10.42.0.0", "10.42.0.1")
FUERA = ("100.101.102.103", "10.42.0.2", "10.42.3.4", "203.0.113.9")
OPERADOR = [("dgx-lan-operador", "traefik-lan"), ("dgx-edge-proof", "traefik-lan")]
PANEL = ESCRITURAS + SECRETARIA + ESCALAR + LECTURAS_ABIERTAS + CONTROL_SET + [
    ("GET", p) for p in ("/api/identidad", "/nova", "/cine", "/casa", "/alarma", "/api/app/casa/mapa",
                         "/api/app/alarma/estado", "/cuentas", "/plaud", "/quiosco")]


class LanOperador(unittest.TestCase):
    def test_en_la_red_de_casa_nada_del_panel_pide_login(self):
        for donde, host in HOSTS:
            lista = rutas(ROOT, *donde)
            for ip in LAN:
                for method, path in PANEL:
                    ruta = gana(lista, host, ip, method, path)
                    if ruta["services"][0]["name"] == "dgx-messages":
                        continue
                    with self.subTest(f"{host} {ip} {method} {path}"):
                        self.assertEqual(cadena(ruta), OPERADOR)

    def test_fuera_de_la_red_de_casa_nadie_es_operador(self):
        for donde, host in HOSTS:
            lista = rutas(ROOT, *donde)
            for ip in FUERA:
                for method, path in PANEL:
                    with self.subTest(f"{host} {ip} {method} {path}"):
                        self.assertNotIn(OPERADOR[0], cadena(gana(lista, host, ip, method, path)))

    def test_toda_ruta_al_panel_fija_o_vacia_la_cabecera(self):
        """Si una ruta la dejara pasar, cualquiera se la pondría y sería operador (o lector de tailnet)."""
        fijan = {"dgx-lan-operador", "dgx-lan-identidad-dani", "dgx-strip-identity-headers"}
        lector = "dgx-tailnet-lector"
        for fichero in sorted((ROOT / "networking").rglob("*.yaml")):
            for doc in yaml.safe_load_all(fichero.read_text()):
                if not doc:
                    continue
                if doc.get("kind") == "Middleware" and doc["metadata"]["name"] in fijan | {lector}:
                    cab = doc["spec"]["headers"]["customRequestHeaders"]
                    if doc["metadata"]["name"] == lector:
                        self.assertEqual(cab.get("X-Dgx-Tailnet-Lector"), "1", fichero.name)
                    else:
                        self.assertEqual(cab.get("X-Dgx-Lan-Operador"),
                                         "1" if doc["metadata"]["name"] == "dgx-lan-operador" else "", fichero.name)
                        self.assertEqual(cab.get("X-Dgx-Tailnet-Lector"), "", fichero.name)
                for ruta in (doc.get("spec", {}).get("routes") or []) if doc.get("kind") == "IngressRoute" else []:
                    nombres = {m["name"] for m in ruta.get("middlewares", [])}
                    if "dgx-dashboard-ui" in [s.get("name") for s in ruta.get("services", [])] and not any(
                            "redirect" in n for n in nombres):
                        with self.subTest(f"{fichero.name} {doc['metadata']['name']} {ruta.get('priority')}"):
                            self.assertTrue(nombres & fijan)


if __name__ == "__main__":
    unittest.main()
