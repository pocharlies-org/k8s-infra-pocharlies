"""INFRA-2530: el cliente dgx-messages admite como vuelta de cierre de sesión las tres raíces y ninguna más."""
import pathlib
import unittest

import yaml

BASE = pathlib.Path(__file__).resolve().parents[1] / "platform/keycloak-next"
URIS = "##".join(f"https://{h}.e-dani.com/" for h in ("messages.lan", "dgx", "messages"))


class SalidaDgxMessagesContract(unittest.TestCase):
    def test_lista_exacta_en_job_y_script(self):
        job = next(d for d in yaml.safe_load_all((BASE / "dgx-messages-client.yaml").read_text()) if d["kind"] == "Job")
        [contenedor] = job["spec"]["template"]["spec"]["containers"]
        env = {e["name"]: e.get("value") for e in contenedor["env"]}
        self.assertEqual(env["POST_LOGOUT_REDIRECT_URI"], URIS)
        script = (BASE / "scripts/dgx-messages-client.sh").read_text()
        self.assertIn(f'POST_LOGOUT_URIS="{URIS}"', script)
        self.assertIn('[ "${actual}" = "${POST_LOGOUT_REDIRECT_URI}" ]', script)


if __name__ == "__main__":
    unittest.main()
