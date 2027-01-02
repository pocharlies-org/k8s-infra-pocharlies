"""INFRA-2527 (MSG-100): messages.e-dani.com, entrada pública única de Messages+.

Sin sesión, 401 (forward-auth sin sso-errors); ninguna regla da identidad por IP; la única excepción de sesión
es la de la app Mac (GET/HEAD, User-Agent DGXSesion/1, página y estáticos); lo que no usa la app va al 404.
"""
import pathlib
import unittest
from urllib.parse import parse_qs, urlsplit

import yaml

from tests.traefik_rules import cadena, gana, rutas

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOST = "messages.e-dani.com"
FICHERO = "networking/traefik-edge/messages-public.yaml"
RUTAS = rutas(ROOT, FICHERO, "edge-messages-public")
STRIP = ("dgx-strip-identity-headers", "traefik-edge")
PRUEBA = ("dgx-edge-proof", "traefik-edge")
SOCIAL = ("sso-forward-auth-social", "keycloak")
SESION = ("sso-forward-auth", "keycloak")
UA_MAC = {"User-Agent": "DGXMessages/1 DGXSesion/1"}
EMBED = {"embed": "app"}

PAGINA = [
    ("/messages", EMBED),
    ("/static/messages/dist/app.js", None),
    ("/static/vendor/react/react.production.min.js", None),
    ("/static/vendor/fonts/fonts-v22-v20.css", None),
    ("/static/colors_and_type.css", None),
    ("/static/tokens.css", None),
    ("/static/favicon.svg", None),
]
CHASIS = [
    ("/static/navbar.js", None),
    ("/static/navbar.css", None),
    ("/static/responsive.css", None),
    ("/static/inferencia/src/ui/themes.css", None),
    ("/static/vendor/gsap/gsap.min.js", None),
]
API = [
    ("GET", "/api/identidad"),
    ("GET", "/api/messages/accounts"),
    ("GET", "/api/messages/stream"),
    ("GET", "/api/messages/media-blob/1"),
    ("POST", "/api/messages/app-attest/attest"),
    ("POST", "/api/messages/conversations/1/send-media"),
]
# INFRA-2529: vinculación de cuentas. Siempre con sesión, también con el User-Agent de la app Mac.
VINCULAR = [
    ("GET", "/social", EMBED),
    ("HEAD", "/social", EMBED),
    ("GET", "/social", None),
    ("GET", "/static/social/dist/app.js", None),
    ("GET", "/api/social/config", None),
    ("GET", "/api/social/status", None),
    ("GET", "/api/social/pairing/whatsapp", None),
    ("GET", "/api/social/me/telegram", None),
    ("POST", "/api/social/pairing/whatsapp/start", None),
    ("POST", "/api/social/pairing/telegram/start", None),
    ("POST", "/api/social/pairing/telegram/password", None),
]
FUERA = [
    ("POST", "/", None),
    ("GET", "//", None),
    ("GET", "/x", None),
    ("GET", "/messages", None),
    ("POST", "/social", EMBED),
    ("POST", "/static/social/dist/app.js", None),
    ("DELETE", "/api/social/pairing/whatsapp", None),
    ("GET", "/api/social", None),
    ("GET", "/static/chasis-marco.js", None),
    ("GET", "/api/messages", None),
    ("GET", "/api/app/push/token", None),
    ("GET", "/api/app/pagos", None),
    ("GET", "/api/autoreply/rules", None),
    ("GET", "/api/whatsapp/x", None),
    ("GET", "/oauth2/sign_in", None),
    ("POST", "/api/identidad/x", None),
    ("POST", "/static/navbar.js", None),
]


def _gana(method, path, query=None, headers=None, ip="203.0.113.9"):
    ruta = gana(RUTAS, HOST, ip, method, path, headers=headers, query=query)
    assert ruta is not None, path
    [servicio] = ruta["services"]
    return ruta, servicio["name"], cadena(ruta)


class EntradaMessagesContract(unittest.TestCase):
    def test_sin_identidad_por_ip_ni_redireccion_al_login(self):
        for ruta in RUTAS:
            self.assertNotIn("ClientIP", ruta["match"])
            self.assertEqual(cadena(ruta)[0], STRIP, ruta["match"])
            for nombre, _ in cadena(ruta):
                self.assertNotIn(nombre, ("sso-errors", "sso-chain", "sso-social"))

    def test_pagina_y_api_con_sesion(self):
        casos = [("GET", p, q) for p, q in PAGINA] + [(m, p, None) for m, p in API]
        for method, path, query in casos:
            with self.subTest(path):
                _, servicio, chain = _gana(method, path, query)
                self.assertEqual((servicio, chain), ("edge-dgx-messages", [STRIP, SOCIAL]))

    def test_lo_del_panel_con_sesion_y_prueba_de_borde(self):
        casos = [("POST", "/api/app/push/token")] + [("GET", p) for p, _ in CHASIS]
        for method, path in casos:
            with self.subTest(path):
                _, servicio, chain = _gana(method, path)
                self.assertEqual((servicio, chain), ("dgx-dashboard-ui", [STRIP, SESION, PRUEBA]))

    def test_excepcion_mac_solo_pagina_y_estaticos(self):
        for path, query in PAGINA + CHASIS:
            for method in ("GET", "HEAD"):
                with self.subTest(f"{method} {path}"):
                    ruta, _, chain = _gana(method, path, query, UA_MAC)
                    self.assertEqual(ruta["priority"], 500)
                    self.assertFalse([n for n, _ in chain if n.startswith("sso-")])
            with self.subTest(f"POST {path}"):
                self.assertNotEqual(_gana("POST", path, query, UA_MAC)[0]["priority"], 500)
        for method, path in API + [("POST", "/api/app/push/token")]:
            with self.subTest(path):
                self.assertTrue([n for n, _ in _gana(method, path, headers=UA_MAC)[2] if n.startswith("sso-")])

    def test_vincular_cuentas_siempre_con_sesion(self):
        for method, path, query in VINCULAR:
            for headers in (None, UA_MAC):
                with self.subTest(f"{method} {path} {headers}"):
                    _, servicio, chain = _gana(method, path, query, headers)
                    self.assertEqual((servicio, chain), ("edge-dgx-messages", [STRIP, SOCIAL]))

    def test_oauth2(self):
        for nombre in ("auth", "start", "callback", "sign_out", "userinfo"):
            with self.subTest(nombre):
                _, servicio, chain = _gana("GET", f"/oauth2/{nombre}")
                self.assertEqual((servicio, chain), ("edge-oauth2-proxy", [STRIP]))

    def test_raiz_manda_a_entrar_con_destino_fijo(self):
        for method in ("GET", "HEAD"):
            _, _, chain = _gana(method, "/", {"rd": "https://otro.example/"})
            self.assertEqual(chain, [STRIP, ("messages-root-to-login", "traefik-edge")])
        [redir] = [d["spec"]["redirectRegex"] for d in yaml.safe_load_all((ROOT / FICHERO).read_text())
                   if d["kind"] == "Middleware"]
        self.assertEqual(redir["regex"], "^.*$")
        self.assertNotIn("$", redir["replacement"])
        destino = urlsplit(redir["replacement"])
        self.assertEqual((destino.netloc, destino.path), (HOST, "/oauth2/start"))
        self.assertEqual(parse_qs(destino.query), {"rd": [f"https://{HOST}/messages?embed=app"]})

    def test_lo_demas_404(self):
        for method, path, query in FUERA:
            for headers in (None, UA_MAC):
                with self.subTest(f"{method} {path} {headers}"):
                    self.assertEqual(_gana(method, path, query, headers)[1], "edge-static-server")


if __name__ == "__main__":
    unittest.main()
