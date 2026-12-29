"""INFRA-2343: whatsapp-qr.e-dani.com publica sin login SOLO la página del QR, su imagen y su estado."""
import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUTA = "networking/traefik-edge/whatsapp-qr-public.yaml"


class WhatsappQrRoute(unittest.TestCase):
    def test_un_host_tres_rutas_get_y_nada_mas(self):
        (route,) = yaml.safe_load((ROOT / RUTA).read_text())["spec"]["routes"]
        self.assertEqual(re.findall(r"Host\(`([^`]+)`\)", route["match"]), ["whatsapp-qr.e-dani.com"])
        self.assertEqual(re.findall(r"Path\w*\(`([^`]+)`\)", route["match"]), ["/qr/page", "/qr", "/status"])
        self.assertNotIn("PathPrefix", route["match"])
        self.assertIn("Method(`GET`)", route["match"])
        self.assertIn(RUTA, (ROOT / "kustomization.yaml").read_text())


if __name__ == "__main__":
    unittest.main()
