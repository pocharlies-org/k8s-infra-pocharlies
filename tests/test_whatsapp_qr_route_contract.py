"""INFRA-2343: whatsapp-qr.e-dani.com redirige (tres rutas GET) a la página del QR con SSO."""
import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUTA = "networking/traefik-edge/whatsapp-qr-public.yaml"
DESTINO = "https://whatsapp.e-dani.com/qr/page"


class WhatsappQrRoute(unittest.TestCase):
    def setUp(self):
        self.docs = [d for d in yaml.safe_load_all((ROOT / RUTA).read_text()) if d]

    def test_un_host_tres_rutas_get_y_nada_mas(self):
        route = next(d for d in self.docs if d["kind"] == "IngressRoute")["spec"]["routes"]
        self.assertEqual(len(route), 1)
        route = route[0]
        self.assertEqual(re.findall(r"Host\(`([^`]+)`\)", route["match"]), ["whatsapp-qr.e-dani.com"])
        self.assertEqual(re.findall(r"Path\w*\(`([^`]+)`\)", route["match"]), ["/qr/page", "/qr", "/status"])
        self.assertNotIn("PathPrefix", route["match"])
        self.assertIn("Method(`GET`)", route["match"])
        self.assertEqual(route["middlewares"], [{"name": "whatsapp-qr-redirect", "namespace": "traefik-edge"}])
        self.assertEqual(route["services"], [{"name": "whatsapp-connector", "namespace": "whatsapp-mcp", "port": 3001}])
        self.assertIn(RUTA, (ROOT / "kustomization.yaml").read_text())

    def test_redirige_a_la_pagina_con_sso_y_sin_cadena_de_login(self):
        mw = next(d for d in self.docs if d["kind"] == "Middleware")
        redirect = mw["spec"]["redirectRegex"]
        self.assertEqual(redirect["replacement"], "https://whatsapp.e-dani.com${1}")
        self.assertIs(redirect["permanent"], False)
        self.assertEqual(
            re.sub(redirect["regex"], redirect["replacement"].replace("${1}", r"\1"),
                   "https://whatsapp-qr.e-dani.com/qr/page"),
            DESTINO,
        )
        self.assertFalse(any(m["name"].startswith("sso-") for m in mw.get("spec", {}).get("middlewares", [])))
        self.assertFalse(any(
            m["name"].startswith("sso-")
            for d in self.docs if d["kind"] == "IngressRoute"
            for r in d["spec"]["routes"] for m in (r.get("middlewares") or [])
        ))


if __name__ == "__main__":
    unittest.main()
