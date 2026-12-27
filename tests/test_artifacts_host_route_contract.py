"""INFRA-2175: cara LAN de artifacts.e-dani.com y el 404 de s3.e-dani.com/artifacts/u/.

Los artifacts de u/ son privados: solo salen pasando por el portero, con la ruta reescrita ANTES del
forwardAuth, sin cookie ni Authorization hacia el almacén y con la CSP sandbox del chart.
"""
import pathlib
import re
import sys
import unittest

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from traefik_rules import cadena, gana, rutas  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUTA = "networking/traefik-lan/artifacts-host-lan.yaml"
HOST = "artifacts.e-dani.com"
IP = "192.168.50.10"


def _mws():
    docs = yaml.safe_load_all((ROOT / RUTA).read_text())
    return {d["metadata"]["name"]: d["spec"] for d in docs if d["kind"] == "Middleware"}


class ArtifactsHostLan(unittest.TestCase):
    def setUp(self):
        self.routes = rutas(ROOT, RUTA, "lan-artifacts-host")

    def _gana(self, path, method="GET"):
        return gana(self.routes, HOST, IP, method, path)

    def test_un_artifact_se_reescribe_y_pasa_por_el_portero_antes_del_almacen(self):
        for path, primero, destino in (("/e2e-panel", "artifacts-host-index", "/artifacts/u/e2e-panel/index.html"),
                                       ("/e2e-pdf/a/b.pdf", "artifacts-host-file", "/artifacts/u/e2e-pdf/a/b.pdf")):
            ruta = self._gana(path)
            self.assertEqual([n for n, _ in cadena(ruta)],
                             [primero, "artifacts-host-gate-auth", "artifacts-host-strip", "artifacts-host-csp"])
            rw = _mws()[primero]["replacePathRegex"]
            self.assertEqual(re.sub(rw["regex"], rw["replacement"].replace("$1", r"\1"), path), destino)
            self.assertEqual(ruta["services"][0]["name"], "objectstore-edge")

    def test_el_almacen_no_recibe_cookie_ni_authorization_y_la_csp_es_la_del_chart(self):
        mws = _mws()
        quita = mws["artifacts-host-strip"]["headers"]["customRequestHeaders"]
        self.assertEqual((quita["Cookie"], quita["Authorization"]), ("", ""))
        self.assertEqual(mws["artifacts-host-csp"]["headers"]["customResponseHeaders"]["Content-Security-Policy"],
                         "sandbox allow-scripts allow-downloads")
        self.assertIs(mws["artifacts-host-gate-auth"]["forwardAuth"]["trustForwardHeader"], False)

    def test_al_almacen_solo_llega_por_la_cadena_con_portero(self):
        con_almacen = [r for r in self.routes if r["services"][0]["name"] == "objectstore-edge"]
        self.assertEqual(len(con_almacen), 2)
        for ruta in con_almacen:
            self.assertIn("artifacts-host-gate-auth", [n for n, _ in cadena(ruta)])

    def test_ni_lan_pub_g_del_bucket_ni_gate_ni_escrituras(self):
        for path in ("/_gate/auth", "/_gate/request", "/_gate/plugin/authz"):
            self.assertIsNone(self._gana(path), path)
        # /lan, /pub y /g son nombres de artifact: caen en u/, nunca en la raíz del bucket
        for path in ("/lan/index.json", "/pub/x", "/g/a/b"):
            self.assertEqual(cadena(self._gana(path))[0][0], "artifacts-host-file", path)
        self.assertIsNone(self._gana("/e2e-panel", "PUT"))

    def test_panel_raiz_y_login(self):
        for path, servicio in (("/admin", "artifact-gate"), ("/e2e-panel/admin", "artifact-gate"),
                               ("/dex/auth/google", "dex"), ("/dex/token", "dex"),
                               ("/oauth2-artifacts/sign_in", "oauth2-proxy-artifacts")):
            self.assertEqual(self._gana(path)["services"][0]["name"], servicio, path)
        self.assertEqual(cadena(self._gana("/")), [("artifacts-host-root", "traefik-lan")])
        self.assertIsNone(self._gana("/oauth2-artifacts/auth"))

    def test_el_borde_no_tiene_ruta_para_este_host(self):
        for f in (ROOT / "networking/traefik-edge").glob("*.yaml"):
            self.assertNotIn(f"Host(`{HOST}`)", f.read_text(), f.name)


class PrivadosDan404EnS3(unittest.TestCase):
    def test_u_da_404_en_las_dos_caras(self):
        for fichero, nombre, prioridad in (("networking/traefik-lan/artifacts-lan.yaml", "lan-artifacts", 400),
                                           ("networking/traefik-edge/artifacts-public.yaml", "artifacts-public", 300)):
            ruta = gana(rutas(ROOT, fichero, nombre), "s3.e-dani.com", IP, "GET", "/artifacts/u/e2e-panel/index.html")
            self.assertEqual(ruta["priority"], prioridad)
            self.assertEqual(cadena(ruta)[0][0], "artifacts-private-404")
            mw = next(d for d in yaml.safe_load_all((ROOT / fichero).read_text()) if d["kind"] == "Middleware")
            self.assertEqual(mw["spec"], {"replacePath": {"path": "/"}})


if __name__ == "__main__":
    unittest.main()
