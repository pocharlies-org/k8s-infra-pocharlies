"""DGX-2434 / DGX-2454 (C8): estáticos sin datos de la consola y del chasis sin SSO,
solo GET/HEAD y solo con user agent `DGXSesion/1`.

La app de Messages+ en Mac inicia sesión en el navegador del sistema (Bearer del cliente
público `dgx-app`) y el WebView carga la consola sin cookie de oauth2-proxy. El borde y su
espejo LAN añaden dos reglas aditivas de prioridad 455 (por encima de la 450; no se toca la
450 ni `sso-social`, y la 460 sigue ganando en rangos de casa) que eximen de SSO exactamente
los estáticos sin datos, solo con `GET`/`HEAD` y `HeaderRegexp(User-Agent, DGXSesion/1)`.
Nada de `/api/*`, `/messages/` ni `/oauth2/*`: siguen con SSO como hoy.

El test evalúa las reglas con el evaluador compartido (`tests/traefik_rules.py`, ampliado
con `HeaderRegexp` y `Query`) para una petición concreta, elige la de más prioridad que casa,
como Traefik, y comprueba destino y cadena de middlewares. La lista de rutas es literal
porque la CI de k8s-infra no puede leer `messages.html` de dgx-messages.
"""
import pathlib
import unittest

from tests.traefik_rules import cadena as _cadena, gana as _gana, rutas as _rutas

ROOT = pathlib.Path(__file__).resolve().parents[1]

EDGE = ("networking/traefik-edge/dgx-dashboard-public.yaml", "edge-dgx-dashboard-public",
        ("dgx.e-dani.com",), "traefik-edge")
LAN = ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host",
       ("dgx.e-dani.com", "dgx.lan.e-dani.com"), "traefik-lan")
RUTAS = (EDGE, LAN)

UA = "DGXMessages/1 DGXSesion/1"
CABECERAS = {"User-Agent": UA}
# Fuera de LAN, tailnet y pods: por el edge es externo y por el espejo LAN no casa la 460.
IP_PUBLICA = "203.0.113.9"
IP_CASA = "192.168.50.23"

# Lista literal (C8(b) y C8(c)): (ruta, query) que debe servir cada regla 455.
MENSAJES = [
    ("/messages", {"embed": "app"}),
    ("/static/messages/", None),
    ("/static/messages/app.jsx", None),
    ("/static/messages/dist/data.js", None),
    ("/static/vendor/react/react.production.min.js", None),
    ("/static/vendor/fonts/inter.woff2", None),
    ("/static/colors_and_type.css", None),
    ("/static/tokens.css", None),
    ("/static/favicon.svg", None),
]
DASHBOARD = [
    ("/static/navbar.js", None),
    ("/static/navbar.css", None),
    ("/static/responsive.css", None),
    ("/static/inferencia/src/ui/themes.css", None),
    ("/static/vendor/gsap/", None),
    ("/static/vendor/gsap/gsap.min.js", None),
]
# Las tres hojas de estilo que inyecta navbar.js: entran en la lista exacta del dictamen.
TRES_HOJAS = ("/static/navbar.css", "/static/responsive.css",
              "/static/inferencia/src/ui/themes.css")

# `match` literal y completo de las 455: una ruta de más en una regla sin SSO tiene que romper.
HOST = {
    "traefik-edge": "Host(`dgx.e-dani.com`)",
    "traefik-lan": "(Host(`dgx.e-dani.com`) || Host(`dgx.lan.e-dani.com`))",
}
COMUN = "(Method(`GET`) || Method(`HEAD`)) && HeaderRegexp(`User-Agent`, `DGXSesion/1`)"
RUTAS_455 = (
    "((Path(`/messages`) && Query(`embed`,`app`)) || PathPrefix(`/static/messages/`)"
    " || PathPrefix(`/static/vendor/react/`) || PathPrefix(`/static/vendor/fonts/`)"
    " || Path(`/static/colors_and_type.css`) || Path(`/static/tokens.css`)"
    " || Path(`/static/favicon.svg`))",
    "(Path(`/static/navbar.js`) || Path(`/static/navbar.css`)"
    " || Path(`/static/responsive.css`) || Path(`/static/inferencia/src/ui/themes.css`)"
    " || PathPrefix(`/static/vendor/gsap/`))",
)

# Destino esperado por (instancia, destino) y namespace de los middlewares de esa instancia.
DESTINO = {
    ("traefik-edge", "mensajes"): (
        {"name": "edge-dgx-messages", "port": 80},
        [("dgx-strip-identity-headers", "traefik-edge")],
    ),
    ("traefik-edge", "dashboard"): (
        {"name": "dgx-dashboard-ui", "namespace": "control-nexus", "port": 80},
        [("dgx-strip-identity-headers", "traefik-edge"),
         ("dgx-edge-proof", "traefik-edge")],
    ),
    ("traefik-lan", "mensajes"): (
        {"name": "dgx-messages", "namespace": "messages", "port": "http"},
        [("dgx-strip-identity-headers", "traefik-lan")],
    ),
    ("traefik-lan", "dashboard"): (
        {"name": "dgx-dashboard-ui", "namespace": "control-nexus", "port": 80},
        [("dgx-strip-identity-headers", "traefik-lan"),
         ("dgx-edge-proof", "traefik-lan")],
    ),
}


def _rutas_de(instancia):
    fichero, nombre = instancia[0], instancia[1]
    return _rutas(ROOT, fichero, nombre)


def _servicio(ruta):
    [servicio] = ruta.get("services") or []
    return {k: v for k, v in servicio.items() if k in ("name", "namespace", "port")}


def _peticiones():
    for ruta, query in MENSAJES:
        yield ruta, query, "mensajes"
    for ruta, query in DASHBOARD:
        yield ruta, query, "dashboard"


class EstaticosMacSinSsoContract(unittest.TestCase):
    def test_get_head_con_user_agent_por_destino(self):
        for instancia in RUTAS:
            _, _, hosts, ns = instancia
            rutas = _rutas_de(instancia)
            for host in hosts:
                for path, query, destino in _peticiones():
                    for method in ("GET", "HEAD"):
                        caso = f"{ns} {host} {method} {path}"
                        with self.subTest(caso):
                            ruta = _gana(rutas, host, IP_PUBLICA, method, path,
                                         headers=CABECERAS, query=query)
                            self.assertIsNotNone(ruta, caso)
                            self.assertEqual(ruta.get("priority"), 455, caso)
                            servicio, cadena = DESTINO[(ns, destino)]
                            self.assertEqual(_servicio(ruta), servicio, caso)
                            self.assertEqual(_cadena(ruta), cadena, caso)
                            self.assertNotIn("sso-chain", [m for m, _ in _cadena(ruta)], caso)
                            self.assertNotIn("sso-social", [m for m, _ in _cadena(ruta)], caso)

    def test_solo_get_y_head(self):
        """POST, PUT, PATCH, DELETE y OPTIONS con DGXSesion/1 no entran por la 455 y siguen tras SSO."""
        for instancia in RUTAS:
            _, _, hosts, ns = instancia
            rutas = _rutas_de(instancia)
            for host in hosts:
                for path, query, _ in _peticiones():
                    for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
                        caso = f"{ns} {host} {method} {path}"
                        with self.subTest(caso):
                            ruta = _gana(rutas, host, IP_PUBLICA, method, path,
                                         headers=CABECERAS, query=query)
                            # dgx.lan.e-dani.com solo existe dentro de la LAN (sin regla 100):
                            # desde fuera de casa no casa ninguna y la 455 no lo toma.
                            if ruta is None:
                                continue
                            self.assertNotEqual(ruta.get("priority"), 455, caso)
                            nombres = [m for m, _ in _cadena(ruta)]
                            self.assertTrue(
                                "sso-chain" in nombres or "sso-social" in nombres,
                                f"{caso}: sigue tras SSO ({_cadena(ruta)})",
                            )

    def test_exige_user_agent(self):
        """Sin DGXSesion/1 en el User-Agent todo responde como hoy (con SSO)."""
        ausencias = [
            None,
            {},
            {"User-Agent": "DGXMessages/1"},
            {"User-Agent": "DGXMessages/1 DGXSesion/2"},
            {"User-Agent": "Mozilla/5.0"},
        ]
        for instancia in RUTAS:
            _, _, hosts, ns = instancia
            rutas = _rutas_de(instancia)
            for host in hosts:
                for path, query, _ in _peticiones():
                    for cabeceras in ausencias:
                        caso = f"{ns} {host} GET {path} {cabeceras!r}"
                        with self.subTest(caso):
                            ruta = _gana(rutas, host, IP_PUBLICA, "GET", path,
                                         headers=cabeceras, query=query)
                            if ruta is None:
                                continue
                            self.assertNotEqual(ruta.get("priority"), 455, caso)
                            nombres = [m for m, _ in _cadena(ruta)]
                            self.assertTrue(
                                "sso-chain" in nombres or "sso-social" in nombres,
                                f"{caso}: sin DGXSesion/1 sigue con SSO ({_cadena(ruta)})",
                            )

    def test_el_user_agent_case_insensitive_y_en_cualquier_posicion(self):
        for cabeceras in ({"user-agent": UA},
                          {"User-Agent": "DGXMessages/2 (Mac) DGXSesion/1"},
                          {"USER-AGENT": "DGXSesion/1"}):
            with self.subTest(cabeceras):
                ruta = _gana(_rutas_de(EDGE), "dgx.e-dani.com", IP_PUBLICA, "GET",
                             "/messages", headers=cabeceras, query={"embed": "app"})
                self.assertEqual(ruta.get("priority"), 455)

    def test_ninguna_ruta_api_mensajes_con_barra_ni_oauth2(self):
        """La 455 no toma /api/*, /messages/ ni /oauth2/*; con DGXSesion/1 el edge sigue pidiendo SSO."""
        prohibidas = [
            ("/api/messages/accounts", None),
            ("/api/messages", None),
            ("/api/messages/stream", None),
            ("/api/identidad", None),
            ("/api/app/push/token", None),
            ("/messages/", None),
            ("/messages/algo", None),
            ("/oauth2/sign_in", None),
            ("/oauth2/sign_out", None),
            ("/oauth2/userinfo", None),
        ]
        for instancia in RUTAS:
            _, _, hosts, ns = instancia
            rutas = _rutas_de(instancia)
            for host in hosts:
                for path, query in prohibidas:
                    for method in ("GET", "HEAD"):
                        caso = f"{ns} {host} {method} {path}"
                        with self.subTest(caso):
                            ruta = _gana(rutas, host, IP_PUBLICA, method, path,
                                         headers=CABECERAS, query=query)
                            if ruta is not None:
                                self.assertNotEqual(ruta.get("priority"), 455, caso)
                                if not path.startswith("/oauth2"):
                                    nombres = [m for m, _ in _cadena(ruta)]
                                    self.assertTrue(
                                        "sso-chain" in nombres or "sso-social" in nombres,
                                        f"{caso}: fuera de la 455 sigue con SSO ({_cadena(ruta)})",
                                    )

    def test_rutas_estrechas_sin_prefijos_ni_extensiones_de_mas(self):
        """No hay prefijos ni comodines de más: cada ruta es exacta o su prefijo literal."""
        fuera = [
            ("/messages", None),
            ("/messages", {"embed": "otro"}),
            ("/messagesX", {"embed": "app"}),
            ("/static/messages", None),
            ("/static/messagesX/app.jsx", None),
            ("/static/colors_and_type.css.bak", None),
            ("/static/colors_and_type.css/extra", None),
            ("/static/tokens.css.extra", None),
            ("/static/favicon.svgz", None),
            ("/static/navbar.js.map", None),
            ("/static/responsive.css/extra", None),
            ("/static/inferencia/src/ui/themes.css.map", None),
            ("/static/inferencia/src/ui/otra.css", None),
            ("/static/vendor/gsapX/a.js", None),
            ("/static/vendor/reactX/a.js", None),
            ("/static/vendor/fontsX/a.woff2", None),
        ]
        for instancia in RUTAS:
            _, _, hosts, ns = instancia
            rutas = _rutas_de(instancia)
            for host in hosts:
                for path, query in fuera:
                    caso = f"{ns} {host} GET {path} {query}"
                    with self.subTest(caso):
                        ruta = _gana(rutas, host, IP_PUBLICA, "GET", path,
                                     headers=CABECERAS, query=query)
                        if ruta is not None:
                            self.assertNotEqual(ruta.get("priority"), 455, caso)

    def test_tres_hojas_css_en_la_lista_exacta(self):
        for hoja in TRES_HOJAS:
            self.assertIn((hoja, None), DASHBOARD)
            for instancia in RUTAS:
                _, _, hosts, ns = instancia
                ruta = _gana(_rutas_de(instancia), hosts[0], IP_PUBLICA, "GET", hoja,
                             headers=CABECERAS)
                self.assertEqual(ruta.get("priority"), 455, f"{ns}: {hoja}")
                self.assertEqual(_servicio(ruta), DESTINO[(ns, "dashboard")][0])

    def test_edge_y_lan_tienen_las_mismas_dos_reglas_455(self):
        """Lista exacta, mismo user agent, mismo metodo y mismos middlewares por destino."""
        for instancia in RUTAS:
            _, _, _, ns = instancia
            reglas = [r for r in _rutas_de(instancia) if r.get("priority") == 455]
            self.assertEqual(len(reglas), 2, f"{ns}: dos reglas 455")
            self.assertEqual(
                sorted(r["match"] for r in reglas),
                sorted(f"{HOST[ns]} && {COMUN} && {rutas}" for rutas in RUTAS_455), ns)
            for regla in reglas:
                self.assertNotIn("sso-chain", [m for m, _ in _cadena(regla)])
                self.assertNotIn("sso-social", [m for m, _ in _cadena(regla)])
        for host in LAN[2]:
            for path, query, destino in _peticiones():
                caso = f"{host} {path}"
                with self.subTest(caso):
                    r_edge = _gana(_rutas_de(EDGE), "dgx.e-dani.com", IP_PUBLICA, "GET",
                                   path, headers=CABECERAS, query=query)
                    r_lan = _gana(_rutas_de(LAN), host, IP_PUBLICA, "GET",
                                  path, headers=CABECERAS, query=query)
                    self.assertEqual(r_edge.get("priority"), 455, caso)
                    self.assertEqual(r_lan.get("priority"), 455, caso)
                    self.assertEqual(_servicio(r_edge), DESTINO[("traefik-edge", destino)][0])
                    self.assertEqual(_servicio(r_lan), DESTINO[("traefik-lan", destino)][0])
                    self.assertEqual(
                        _cadena(r_edge),
                        [(m, "traefik-edge") for m, _ in DESTINO[("traefik-edge", destino)][1]],
                    )
                    self.assertEqual(
                        _cadena(r_lan),
                        [(m, "traefik-lan") for m, _ in DESTINO[("traefik-lan", destino)][1]],
                    )

    def test_la_460_sigue_ganando_en_rangos_de_casa_en_lan(self):
        """DGX-2454: la regla nueva LAN es 455; en casa la 460 (identidad Dani) sigue ganando
        donde la 460 ya cubría la ruta, y la 455 queda por encima de la 300 del resto."""
        rutas = _rutas_de(LAN)
        for path, query, destino in _peticiones():
            en_460 = (path == "/messages" or path.startswith("/static/messages/")
                      or path.startswith("/static/vendor/react/"))
            for host in LAN[2]:
                caso = f"{host} {path}"
                with self.subTest(caso):
                    ruta = _gana(rutas, host, IP_CASA, "GET", path,
                                 headers=CABECERAS, query=query)
                    self.assertIsNotNone(ruta, caso)
                    if en_460:
                        self.assertEqual(ruta.get("priority"), 460, caso)
                        self.assertEqual(_cadena(ruta),
                                         [("dgx-lan-identidad-dani", "traefik-lan")], caso)
                    else:
                        self.assertEqual(ruta.get("priority"), 455, caso)
                        cadena = DESTINO[("traefik-lan", destino)][1]
                        self.assertEqual(_cadena(ruta), cadena, caso)

    def test_en_el_edge_sin_user_agent_la_pagina_sigue_como_hoy(self):
        """Con DGXMessages/1 a secas /messages?embed=app sigue por la 450 con sso-social."""
        rutas = _rutas_de(EDGE)
        for cabeceras, prioridad in (({"User-Agent": "DGXMessages/1"}, 450),
                                     (CABECERAS, 455)):
            with self.subTest(cabeceras):
                ruta = _gana(rutas, "dgx.e-dani.com", IP_PUBLICA, "GET",
                             "/messages", headers=cabeceras, query={"embed": "app"})
                self.assertEqual(ruta.get("priority"), prioridad)
                if prioridad == 450:
                    self.assertEqual(_cadena(ruta),
                                     [("dgx-strip-identity-headers", "traefik-edge"),
                                      ("sso-social", "keycloak")])
                else:
                    self.assertEqual(_cadena(ruta),
                                     [("dgx-strip-identity-headers", "traefik-edge")])

    def test_el_borde_publico_sirve_react_vendor_a_dgx_messages(self):
        """MSG-6: sin el user agent de la app Mac, /static/vendor/react/ del borde
        público va por la 450 a dgx-messages (el dashboard ya no lo sirve, INFRA-265)."""
        rutas = _rutas_de(EDGE)
        for cabeceras in ({}, {"User-Agent": "Mozilla/5.0"}):
            with self.subTest(cabeceras=cabeceras):
                ruta = _gana(rutas, "dgx.e-dani.com", IP_PUBLICA, "GET",
                             "/static/vendor/react/react.production.min.js",
                             headers=cabeceras)
                self.assertIsNotNone(ruta)
                self.assertEqual(ruta.get("priority"), 450)
                self.assertEqual(_servicio(ruta), {"name": "edge-dgx-messages", "port": 80})
                self.assertEqual(_cadena(ruta),
                                 [("dgx-strip-identity-headers", "traefik-edge"),
                                  ("sso-social", "keycloak")])

    def test_las_reglas_455_no_casan_con_otro_host(self):
        for instancia in RUTAS:
            _, _, _, ns = instancia
            ruta = _gana(_rutas_de(instancia), "otro.e-dani.com", IP_PUBLICA, "GET",
                         "/messages", headers=CABECERAS, query={"embed": "app"})
            self.assertIsNone(ruta, f"{ns}: otro host no casa ninguna regla del fichero")


if __name__ == "__main__":
    unittest.main()
