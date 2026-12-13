"""INFRA-1767: todo segmento `.` o `..` (con `/`, `%2F` o `\\` como separador) es 404 en el borde, en todos los hosts.

Las rutas de abajo son la ruta de enrutado de Traefik v3.7.1: los no reservados ya decodificados (%2e -> .), `%2F`
sigue codificado y los `..` literales ya los limpió sanitizePath (por eso no aparecen aquí).
"""
import pathlib
import re
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "networking" / "traefik-edge" / "dot-segments-404.yaml"

BLOCKED = [
    "/api/paseo-sync/..%2F..%2Fhealthz",
    "/api/paseo-sync/..%2f..%2fstatic%2fentregas.html",
    "/api%2F..%2Fstatic",
    "/x/.%2Fy",
    "/..%2F",
    "/x/..\\y",
    "/x/%2E%2E%2Fy",
]
ALLOWED = [
    "/",
    "/static/app.js",
    "/.well-known/acme-challenge/abc",
    "/files/backup.tar.gz",
    "/x/...",
    "/x/..y",
    "/x/a..b/",
    "/api/a%2Fb.json",
]


def _docs():
    return [d for d in yaml.safe_load_all(MANIFEST.read_text()) if d]


def _route():
    ir = next(d for d in _docs() if d["kind"] == "IngressRoute")
    (route,) = ir["spec"]["routes"]
    return ir, route


class EdgeDotSegments404(unittest.TestCase):
    def test_regex_matches_whole_dot_segments_only(self):
        _, route = _route()
        m = re.fullmatch(r"PathRegexp\(`(.+)`\)", route["match"])
        self.assertIsNotNone(m, "the rule must be a bare PathRegexp: no Host, so it covers every edge host")
        rx = re.compile(m.group(1))
        for p in BLOCKED:
            self.assertTrue(rx.search(p), f"{p} must be 404")
        for p in ALLOWED:
            self.assertFalse(rx.search(p), f"{p} must keep routing normally")

    def test_answers_404_at_the_edge(self):
        ir, route = _route()
        self.assertEqual(ir["spec"]["ingressClassName"], "traefik-edge")
        self.assertEqual([s["name"] for s in route["services"]], ["edge-static-server"])
        mw = next(d for d in _docs() if d["kind"] == "Middleware")
        self.assertEqual(route["middlewares"][0]["name"], mw["metadata"]["name"])
        self.assertEqual(mw["spec"], {"replacePath": {"path": "/"}})

    def test_outranks_every_other_edge_route(self):
        _, route = _route()
        others = []
        for path in ROOT.rglob("*.yaml"):
            if path == MANIFEST or ".git" in path.parts:
                continue
            try:
                docs = list(yaml.safe_load_all(path.read_text()))
            except (yaml.YAMLError, UnicodeDecodeError):
                continue
            for d in docs:
                if not isinstance(d, dict):
                    continue
                spec = d.get("spec") or {}
                if d.get("kind") == "IngressRoute" and spec.get("ingressClassName") == "traefik-edge":
                    others += [r.get("priority", 0) for r in spec.get("routes", [])]
        self.assertTrue(others)
        self.assertGreater(route["priority"], max(int(p) for p in others))


if __name__ == "__main__":
    unittest.main()
