"""/dashboard-viewers: acceso de SOLO VER al panel (SC-4138, lección del acceso temporal de Jordi).

El proxy compartido del panel deja entrar a este grupo, pero no le abre ninguna escritura: los POST
del panel siguen exigiendo sesión (el contrato de middlewares lo fija
test_dgx_lan_sso_secretaria_escrituras_contract.py, con PyYAML en su job) y el backend pide
`/edani-admins` (guarda_cluster.py de dgx-infra). Aquí, sin yaml — el job `keycloak-rbac-contract`
no lo instala —, los dos bordes propios del grupo:

* `allowed_groups` del proxy = exactamente admins + operators + dashboard-viewers (la puerta de login);
* el grupo no aparece en ningún otro manifiesto salvo la declaración de membresía de INFRA-1741
  (agent-jake-user-job.yaml: un principal de lectura, no un permiso) — no puede acabar habilitando nada más.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROXY = "platform/keycloak-next/oauth2-proxy.yaml"


def _allowed_groups():
    raw = (ROOT / PROXY).read_text(encoding="utf-8")
    m = re.search(r"^\s*allowed_groups\s*=\s*(\[.*\])", raw, re.MULTILINE)
    assert m, f"{PROXY}: no encuentro allowed_groups"
    return m.group(1)


class DashboardViewers(unittest.TestCase):
    def test_allowed_groups_del_proxy_incluye_el_grupo_de_lectura(self):
        self.assertEqual(_allowed_groups(),
                         '[ "/edani-admins", "/edani-operators", "/dashboard-viewers" ]')

    # INFRA-1741: el Job de fixtures declara en este grupo la membresía de
    # agent-jake@e-dani.com (la identidad de lectura del Chrome compartido de
    # los agentes, hallazgo SC-7760) — un principal, no un permiso. La guarda
    # sigue prohibiendo el grupo en cualquier otro manifiesto.
    PERMITIDOS = {PROXY, "platform/keycloak-next/agent-jake-user-job.yaml"}

    def test_el_grupo_no_habilita_nada_fuera_del_proxy(self):
        """Drift: /dashboard-viewers solo puede vivir en el cfg del proxy (y en
        la declaración de membresía de INFRA-1741). Que aparezca en cualquier
        otro manifiesto (middlewares, whitelists, chains) significaría que alguien le dio un permiso más."""
        for path in sorted((ROOT / "networking").rglob("*.yaml")) + sorted((ROOT / "platform").rglob("*.yaml")):
            if path.relative_to(ROOT).as_posix() in self.PERMITIDOS:
                continue
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertNotIn("/dashboard-viewers", path.read_text(encoding="utf-8"),
                                 f"{path}: el grupo de solo ver aparece fuera del oauth2-proxy")


if __name__ == "__main__":
    unittest.main()
