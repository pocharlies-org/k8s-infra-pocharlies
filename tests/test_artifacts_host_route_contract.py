"""INFRA-2175/INFRA-2178: caras LAN y pública de artifacts.e-dani.com y el 404 de s3.e-dani.com/artifacts/u/.

Los artifacts de u/ son privados: solo salen pasando por el portero, con la ruta reescrita ANTES del
forwardAuth, sin cookie ni Authorization hacia el almacén y con la CSP sandbox del chart. La cara
pública (INFRA-2178) es la misma cadena en traefik-edge, sin las rutas internas de Dex.
"""
import pathlib
import re
import sys
import unittest

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from traefik_rules import cadena, gana, rutas  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOST = "artifacts.e-dani.com"
IP = "192.168.50.10"
CSP = "sandbox allow-scripts allow-downloads"
# Las cabeceras de firma del chart y la selección del backend para la vista de administrador.
AUTH_RESPONSE_HEADERS = ["Authorization", "X-Amz-Date", "X-Amz-Content-Sha256", "X-Artifact-View"]

LAN = {
    "nombre": "lan",
    "fichero": "networking/traefik-lan/artifacts-host-lan.yaml",
    "ruta": "lan-artifacts-host",
    "ns": "traefik-lan",
    "almacen": ("objectstore-edge", "objectstore-edge"),
    "gate": ("artifact-gate", "artifacts"),
    "dex": ("dex", "artifacts"),
    "oauth": ("oauth2-proxy-artifacts", "artifacts"),
    "dex_interno": True,
}
EDGE = {
    "nombre": "edge",
    "fichero": "networking/traefik-edge/artifacts-host-edge.yaml",
    "ruta": "edge-artifacts-host",
    "ns": "traefik-edge",
    "almacen": ("objectstore-edge-ext", "traefik-edge"),
    "gate": ("artifact-gate-ext", "traefik-edge"),
    "dex": ("dex-ext", "traefik-edge"),
    "oauth": ("oauth2-proxy-artifacts-ext", "traefik-edge"),
    "dex_interno": False,
}


def _docs(fichero):
    return [d for d in yaml.safe_load_all((ROOT / fichero).read_text()) if d]


def _mws(fichero):
    return {d["metadata"]["name"]: d["spec"] for d in _docs(fichero) if d["kind"] == "Middleware"}


class _Cara:

    def setUp(self):
        self.c = self.CARA
        self.routes = rutas(ROOT, self.c["fichero"], self.c["ruta"])
        self.index = self.c["nombre"] + "-artifacts-index"
        self.routes += rutas(ROOT, self.c["fichero"], self.index)
        self.view = next(d["spec"] for d in _docs(self.c["fichero"])
                         if d["metadata"]["name"] == self.c["nombre"] + "-artifacts-view")

    def _gana(self, path, method="GET"):
        return gana(self.routes, HOST, IP, method, path)

    def _servicio(self, ruta):
        return (ruta["services"][0]["name"], ruta["services"][0].get("namespace", ""))

    def test_un_artifact_se_reescribe_y_pasa_por_el_portero_antes_del_almacen(self):
        for path, primero, destino in (("/e2e-panel", "artifacts-host-index", "/artifacts/u/e2e-panel/index.html"),
                                       ("/e2e-pdf/a/b.pdf", "artifacts-host-file", "/artifacts/u/e2e-pdf/a/b.pdf")):
            ruta = self._gana(path)
            pasos = cadena(ruta)
            if primero == "artifacts-host-index":
                self.assertNotIn("services", ruta)
                self.assertEqual(self.view["parentRefs"], [{"name": self.index}])
                ruta = gana(self.view["routes"], HOST, IP, "GET", destino)
                pasos += cadena(ruta)
            self.assertEqual([n for n, _ in pasos],
                             [primero, "artifacts-host-gate-auth", "artifacts-host-strip", "artifacts-host-csp"])
            rw = _mws(self.c["fichero"])[primero]["replacePathRegex"]
            self.assertEqual(re.sub(rw["regex"], rw["replacement"].replace("$1", r"\1"), path), destino)
            self.assertEqual(self._servicio(ruta), self.c["almacen"])

    def test_el_almacen_no_recibe_cookie_ni_authorization_y_la_csp_es_la_del_chart(self):
        mws = _mws(self.c["fichero"])
        quita = mws["artifacts-host-strip"]["headers"]["customRequestHeaders"]
        self.assertEqual((quita["Cookie"], quita["Authorization"]), ("", ""))
        self.assertEqual(mws["artifacts-host-csp"]["headers"]["customResponseHeaders"]["Content-Security-Policy"], CSP)
        gate = mws["artifacts-host-gate-auth"]["forwardAuth"]
        self.assertIs(gate["trustForwardHeader"], False)
        self.assertEqual(gate["authResponseHeaders"], AUTH_RESPONSE_HEADERS)
        self.assertEqual(gate["address"], "http://artifact-gate.artifacts.svc.cluster.local:8081/_gate/auth")

    def test_al_almacen_solo_llega_por_la_cadena_con_portero(self):
        for ruta in self.routes:
            if not ruta.get("services") or self._servicio(ruta) == self.c["almacen"]:
                self.assertIn("artifacts-host-gate-auth", [n for n, _ in cadena(ruta)])

    def test_solo_la_senal_del_portero_elige_el_html_de_administrador(self):
        for valor, servicio in (("admin", "gate"), ("", "almacen"), ("no-admin", "almacen")):
            ruta = gana(self.view["routes"], HOST, IP, "GET", "/artifacts/u/demo/index.html",
                        headers={"X-Artifact-View": valor})
            self.assertEqual(self._servicio(ruta), self.c[servicio])
            esperado = ["artifacts-host-csp"]
            if servicio == "almacen":
                esperado.insert(0, "artifacts-host-strip")
            self.assertEqual([n for n, _ in cadena(ruta)], esperado)

    def test_ni_lan_pub_g_del_bucket_ni_gate_ni_escrituras(self):
        for path in ("/_gate/auth", "/_gate/request", "/_gate/plugin/authz"):
            self.assertIsNone(self._gana(path), path)
        # /lan, /pub y /g son nombres de artifact: caen en u/, nunca en la raíz del bucket
        for path in ("/lan", "/pub", "/g"):
            self.assertEqual(cadena(self._gana(path))[0][0], "artifacts-host-index", path)
        for path in ("/lan/index.json", "/pub/x", "/g/a/b"):
            self.assertEqual(cadena(self._gana(path))[0][0], "artifacts-host-file", path)
        self.assertIsNone(self._gana("/e2e-panel", "PUT"))

    def test_panel_raiz_y_login(self):
        for path, servicio in (("/admin", self.c["gate"]), ("/e2e-panel/admin", self.c["gate"]),
                               ("/dex/auth/google", self.c["dex"]),
                               ("/oauth2-artifacts/sign_in", self.c["oauth"])):
            self.assertEqual(self._servicio(self._gana(path)), servicio, path)
        self.assertEqual(cadena(self._gana("/")), [("artifacts-host-root", self.c["ns"])])
        self.assertIsNone(self._gana("/oauth2-artifacts/auth"))


class ArtifactsHostLan(_Cara, unittest.TestCase):
    CARA = LAN

    def test_los_endpoints_internos_de_dex_son_de_la_cara_lan(self):
        for path in ("/dex/token", "/dex/keys", "/dex/.well-known/openid-configuration", "/dex/userinfo"):
            self.assertEqual(self._servicio(self._gana(path)), LAN["dex"], path)


class ArtifactsHostEdge(_Cara, unittest.TestCase):
    CARA = EDGE

    def test_sin_las_rutas_internas_de_dex(self):
        for path in ("/dex/token", "/dex/keys", "/dex/.well-known/openid-configuration", "/dex/userinfo"):
            self.assertIsNone(self._gana(path), path)

    def test_ingressroute_y_middlewares_en_traefik_edge_sin_anotaciones_de_external_dns(self):
        docs = _docs(EDGE["fichero"])
        ir = next(d for d in docs if d["kind"] == "IngressRoute")
        self.assertEqual(ir["metadata"]["namespace"], "traefik-edge")
        self.assertEqual(ir["spec"].get("ingressClassName"), "traefik-edge")
        for doc in docs:
            self.assertEqual(doc["metadata"]["namespace"], "traefik-edge")
            self.assertFalse([a for a in doc["metadata"].get("annotations", {}) if "external-dns" in a],
                             doc["metadata"]["name"])
        for ruta in ir["spec"]["routes"]:
            for m in ruta.get("middlewares", []):
                self.assertEqual(m.get("namespace"), "traefik-edge", m)
            for s in ruta["services"]:
                if s.get("kind") == "TraefikService":
                    continue
                self.assertEqual(s.get("namespace"), "traefik-edge", s)

    def test_los_externalname_apuntan_a_artifacts_y_el_almacen_ya_existe(self):
        externos = {d["metadata"]["name"]: d["spec"] for d in _docs(EDGE["fichero"])
                    if d["kind"] == "Service" and d["spec"].get("type") == "ExternalName"}
        for nombre, destino, puerto in (("artifact-gate-ext", "artifact-gate.artifacts.svc.cluster.local", 8080),
                                        ("dex-ext", "dex.artifacts.svc.cluster.local", 5556),
                                        ("oauth2-proxy-artifacts-ext",
                                         "oauth2-proxy-artifacts.artifacts.svc.cluster.local", 4180)):
            self.assertEqual(externos[nombre]["externalName"], destino)
            self.assertEqual([p["port"] for p in externos[nombre]["ports"]], [puerto])
        almacen = {d["metadata"]["name"]: d["spec"] for d in _docs("networking/traefik-edge/objectstore-edge-ext.yaml")
                   if d["kind"] == "Service"}[EDGE["almacen"][0]]
        self.assertEqual(almacen["type"], "ExternalName")
        self.assertEqual(almacen["externalName"], "objectstore-edge.objectstore-edge.svc.cluster.local")
        self.assertEqual([p["port"] for p in almacen["ports"]], [8000])

    def test_traefik_edge_no_vigila_el_namespace_artifacts(self):
        values = yaml.safe_load((ROOT / "networking/traefik-edge/values.yaml").read_text())
        for proveedor in ("kubernetesCRD", "kubernetesIngress"):
            self.assertNotIn("artifacts", values["providers"][proveedor]["namespaces"])

    def test_la_cara_publica_esta_en_el_kustomization_y_es_la_unica_del_host_en_el_borde(self):
        recursos = yaml.safe_load((ROOT / "kustomization.yaml").read_text())["resources"]
        self.assertIn(LAN["fichero"], recursos)
        self.assertIn(EDGE["fichero"], recursos)
        for f in (ROOT / "networking/traefik-edge").glob("*.yaml"):
            self.assertEqual(f"Host(`{HOST}`)" in f.read_text(), f.name == "artifacts-host-edge.yaml", f.name)


class LasDosCaras(unittest.TestCase):
    def test_mismos_middlewares_y_reglas_salvo_los_endpoints_internos_de_dex(self):
        self.assertEqual(_mws(LAN["fichero"]), _mws(EDGE["fichero"]))
        def reglas(cara):
            return [(r.get("priority"), r["match"], [m["name"] for m in r.get("middlewares", [])])
                    for r in rutas(ROOT, cara["fichero"], cara["ruta"])
                    if "openid-configuration" not in r["match"]]
        self.assertEqual(reglas(LAN), reglas(EDGE))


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
