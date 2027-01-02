"""DGX-2699: `/regia` y `/regia/*` van tras sso-chain también en traefik-lan (regla 447, por encima
de la 445 de DGX-1896 y de la 300 sin login), como `/nova` (420) y `/alarma` (415). El backend
(`routes_regia.py::_sesion_del_panel`) solo acepta el JWT verificado (DGX-807): la identidad que
estampa Traefik ni el operador de la red de casa no son sesión; sin sso-chain, desde la LAN ni con
cookie llegaría el Bearer y sin sesión se veía la sala."""
import pathlib
import unittest

import yaml

from tests.traefik_rules import cadena, gana, rutas

ROOT = pathlib.Path(__file__).resolve().parents[1]
DGX = ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host")
EDGE = ("networking/traefik-edge/dgx-dashboard-public.yaml", "edge-dgx-dashboard-public")
SSO = [("dgx-strip-identity-headers", "traefik-lan"), ("sso-chain", "keycloak"),
       ("dgx-edge-proof", "traefik-lan")]
RUTAS_REGIA = ("/regia", "/regia/", "/regia/health", "/regia/api/sala", "/regia/sala.css")


class RegiaSSOContract(unittest.TestCase):
    def test_lan_447_regia_tras_sso_y_prueba_de_borde(self):
        lista = rutas(ROOT, *DGX)
        for ip in ("192.168.50.23", "10.42.0.0", "10.42.0.1", "100.101.102.103", "10.42.3.4"):
            for host in ("dgx.e-dani.com", "dgx.lan.e-dani.com"):
                for path in RUTAS_REGIA:
                    with self.subTest(f"{host} {ip} {path}"):
                        self.assertEqual(cadena(gana(lista, host, ip, "GET", path)), SSO)

    def test_cuentas_claude_pide_sesion_desde_cualquier_sitio(self):
        """DGX-2757: dgx-api solo acepta el JWT en /api/cuentas-claude; sin sso-chain, en casa nunca llegaría."""
        for donde, ips, hosts in ((DGX, ("192.168.50.23", "10.42.0.1", "100.101.102.103", "10.42.3.4", "203.0.113.9"), ("dgx.e-dani.com",)),
                                  (EDGE, ("192.168.50.23", "100.101.102.103", "203.0.113.9"), ("dgx.e-dani.com",))):
            lista = rutas(ROOT, *donde)
            for ip in ips:
                for host in hosts:
                    for metodo, path in (("GET", "/api/cuentas-claude"), ("POST", "/api/cuentas-claude/sesiones"),
                                         ("DELETE", "/api/cuentas-claude/sesiones/s")):
                        with self.subTest(f"{donde[1]} {ip} {metodo} {path}"):
                            self.assertIn(("sso-chain", "keycloak"), cadena(gana(lista, host, ip, metodo, path)))

    def test_la_ruta_no_lleva_clientip_para_cubrir_lan_y_tailnet(self):
        ruta = next(r for r in rutas(ROOT, *DGX) if r.get("priority") == 447)
        self.assertIn("Path(`/regia`)", ruta["match"])
        self.assertIn("PathPrefix(`/regia/`)", ruta["match"])
        self.assertNotIn("ClientIP(", ruta["match"])

    def test_borde_sigue_con_sso_chain_para_regia(self):
        lista = rutas(ROOT, *EDGE)
        for path in RUTAS_REGIA:
            with self.subTest(path):
                self.assertIn(("sso-chain", "keycloak"),
                              cadena(gana(lista, "dgx.e-dani.com", "203.0.113.9", "GET", path)))

    def test_la_regla_447_es_la_que_gana_en_la_lan(self):
        docs = list(yaml.safe_load_all((ROOT / "networking/traefik-lan/dgx-public-host-lan.yaml").read_text()))
        prioridades = [r.get("priority") for d in docs if d and d.get("kind") == "IngressRoute"
                       and d["metadata"]["name"] == "lan-dgx-dashboard-public-host"
                       for r in d["spec"]["routes"]]
        assert prioridades.count(447) == 1
        assert 447 > max(p for p in prioridades if p and p < 447)


if __name__ == "__main__":
    unittest.main()
