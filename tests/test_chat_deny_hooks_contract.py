"""DGX-2612: el hook de automatizaciones de Open WebUI no se alcanza desde fuera del cluster, tampoco con `%2F`."""
import pathlib
import re
import unittest

MANIFEST = pathlib.Path(__file__).resolve().parents[1] / "networking/traefik-edge/chat-public.yaml"

BLOCKED = [
    "/api/v1/automations/hooks/id/token",
    "/api/v1/automations%2Fhooks/id/token",
    "/api/v1%2fautomations/hooks/id/token",
    "/api%2Fv1/automations/hooks/id/token",
]
ALLOWED = ["/api/v1/automations", "/api/v1/automations/list", "/api/v1/models", "/"]


class ChatDenyHooks(unittest.TestCase):
    def test_deny_rule(self):
        text = MANIFEST.read_text()
        rule = re.search(r"PathRegexp\(`([^`]*hooks)`\)\n\s+priority: (\d+)\n\s+middlewares:\n\s+- name: chat-deny-hooks", text)
        self.assertIsNotNone(rule)
        self.assertGreater(int(rule.group(2)), 100)  # above the bearer rule
        rx = re.compile(rule.group(1))
        for path in BLOCKED:
            self.assertTrue(rx.search(path), path)
        for path in ALLOWED:
            self.assertFalse(rx.search(path), path)
