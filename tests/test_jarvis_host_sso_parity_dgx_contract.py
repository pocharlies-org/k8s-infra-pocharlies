"""DGX-829 (security, F3 de DGX-821): jarvis.e-dani.com y dgx.e-dani.com sirven el mismo backend
(control-nexus/dgx-dashboard-ui) y deben exigir sesión en las mismas rutas desde LAN, tailnet o un pod.

Medido el 12-10-2026: GET https://jarvis.e-dani.com/api/company/control y /api/litellm/keys daban 200
sin sesión, mientras dgx.e-dani.com daba 302 al SSO — el bypass de ClientIP de jarvis (300) no llevaba
el control set que dgx puso tras sso-chain (400) en SC-1192/DGX-809. Este contrato no busca cadenas:
evalúa las reglas de Traefik v3 de los dos hosts, elige la de más prioridad que casa (como Traefik) y
exige que la cadena de middlewares ganadora sea idéntica en ambos para toda petición de la lista.
DGX-1314 (Dani, 27-10): desde casa ya no hay SSO en lo que no autoriza (LAN = Dani, su identidad
estampada). DGX-1539 (Dani, 12-11): lo que autoriza con el JWT (control set y escrituras) vuelve a
sso-chain en los dos hosts. La paridad sigue: misma cadena ganadora en los dos.
"""
import pathlib
import unittest

from tests.traefik_rules import cadena as _cadena, gana as _gana, rutas as _rutas_compartidas

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _rutas(fichero, nombre):
    return _rutas_compartidas(ROOT, fichero, nombre)

JARVIS = ("networking/traefik-lan/public-panels-lan.yaml", "lan-jarvis-public-host", "jarvis.e-dani.com")
DGX = ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host", "dgx.e-dani.com")

# LAN, tailnet y pod: los orígenes del bypass.
DE_CASA = ("100.101.102.103", "10.42.3.4")  # tailnet y pod; la red de casa, en test_dgx_lan_operador_contract.py

# Control set: lecturas que dgx ya protege (regla 400 de lan-dgx-dashboard-public-host).
CONTROL_SET = [("GET", p) for p in (
    "/api/company/control", "/api/company/entregas", "/api/litellm/keys", "/api/litellm/config",
    "/api/messages", "/api/autoreply", "/api/claude-sessions", "/api/hermes-sessions",
    "/api/app/secure/x",
    "/api/app/pagos/lista", "/api/app/alertas/a_x", "/api/app/alarma/estado", "/api/app/push/token", "/api/email/state",
    "/entregas", "/static/entregas/app.js", "/api/model-routing", "/api/hermes-panel", "/api/studio/agent/sessions", "/api/skills-uso/logs",
    "/api/app/inbox", "/api/studio/hermes/chat", "/api/hermes/jarvis/turn",  # DGX-2526
    "/api/jarvis/ws", "/api/jarvis/settings",  # DGX-2655
    "/api/secretaria/despacho/temas", "/despacho-secretaria",
)]
# Escrituras del backend (regla 350): solo por POST; los GET de esas rutas se compran abajo, abiertos.
ESCRITURAS = [("POST", p) for p in (
    "/api/cluster/apply", "/api/cluster/refresh", "/api/compute/mode", "/api/activity/power",
    "/api/llm/uncensored", "/api/llm/dgx3/mode", "/api/kiosco/vista", "/api/kiosco/escritorio",
    "/api/cluster/mode",  # DGX-2254: el selector de los tres modos de los Sparks (ESCRITURA_CLUSTER), en los dos hosts
    "/api/orca/sesion",  # DGX-2031: la sesión de Orca desde el navegador (ESCRITURA_CLUSTER), en los dos hosts
    "/api/estudio/higgsfield/conectar", "/api/estudio/higgsfield/desconectar",  # DGX-2378: OAuth de Higgsfield (ESCRITURA_CLUSTER), como /api/orca/sesion.
    "/api/litellm/background-consumers/aurora-rca/block",
    "/api/litellm/background-consumers/aurora-rca/unblock",
    # DGX-1950 P1.1: cron/run y connectors/restart (ESCRITURA_CLUSTER), en los dos hosts.
    "/api/cron/run", "/api/connectors/restart/telegram-sync",
    # DGX-1951 P2.4: cron/run-reported (ESCRITURA_CLUSTER, DGX-1603 §4), en los dos hosts.
    "/api/cron/run-reported",
)] + [
    # DGX-2276: el interruptor de los workers Mac del mapa (PUT /api/mac-workers/<mac>), en los dos hosts.
    ("GET", "/api/mac-workers"), ("PUT", "/api/mac-workers/mac-casa"),
]
# Máquina a máquina con HMAC propio: debe seguir cayendo en el bypass en los dos hosts.
MAQUINA = [
    ("POST", "/api/kiosco/vista/machine"),
    ("POST", "/api/kiosco/observed/machine"),
    ("POST", "/api/secretaria/despacho/escalar"),
    ("POST", "/api/secretaria/despacho/secretaria-dani/escalar"),
    ("POST", "/api/alarma/estado"), ("POST", "/api/pagos/x"),
    ("POST", "/api/activity/claude/refresh"),  # F1: extensión vscode-claude-cuenta, sin sesión
    ("POST", "/api/llm/dgx3/mode/orden"), ("GET", "/api/llm/dgx3/mode/orden/d3o_x"),  # DGX-1621: Hermes pide la ventana (HMAC V2)
    ("POST", "/api/alertas"), ("GET", "/api/alertas/a_x/imagen"),  # DGX-1628: alerta urgente (firma de máquina) y su imagen (clave k)
    ("POST", "/api/creative/cine/producciones"),  # DGX-1700: alta de producción OpenMontage (HMAC V2 clase studio)
    ("GET", "/api/creative/cine/producciones"),  # DGX-1719: el flujo de /cine por comandos del bot (HMAC V2 clase studio, dgx.cine.gates-machine.v1)
    ("GET", "/api/creative/cine/producciones/huerto-1a2b/estado"),
    ("GET", "/api/creative/cine/producciones/huerto-1a2b/actividad"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/aprobar"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/cambios"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/mensaje"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/reanudar"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/archivar"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/parar"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/tomas"),
    ("POST", "/api/creative/cine/producciones/huerto-1a2b/pregunta"),  # DGX-1780: la pregunta del director a Dani (HMAC V2 clase studio)
]
# Lecturas que la app usa sin sesión (fixtures de dgx-infra): abiertas en los dos hosts.
LECTURAS_ABIERTAS = [("GET", p) for p in (
    "/api/activity", "/api/activity/stream", "/api/compute/mode", "/api/llm/uncensored",
    "/api/llm/dgx3/mode", "/api/kiosco/state",
    "/api/litellm/consumers", "/api/litellm/models",
    "/api/litellm/background-consumers", "/api/cluster/llm/resident-profile",
    "/api/hud/jarvis", "/api/jarvis/latency", "/api/service-health",
)]
# INFRA-732: rutas internas — 404 en el borde (edge-static-server) en los dos hosts, nunca al backend.
INTERNO = [("GET", "/api/interno/ping")]


class ParidadJarvisConDgx(unittest.TestCase):
    def _peticiones(self):
        rutas_j = _rutas(*JARVIS[:2])
        rutas_d = _rutas(*DGX[:2])
        for ip in DE_CASA:
            for method, path in CONTROL_SET + ESCRITURAS + MAQUINA + LECTURAS_ABIERTAS + INTERNO:
                yield (f"{method} {path} desde {ip}",
                       _gana(rutas_j, JARVIS[2], ip, method, path),
                       _gana(rutas_d, DGX[2], ip, method, path))

    def test_dgx2526_app_y_voz_van_tras_sso_en_dgx_y_dgx_lan(self):
        rutas = _rutas(*DGX[:2])
        for host in (DGX[2], "dgx.lan.e-dani.com"):
            for ip in DE_CASA:
                for method, path in (("GET", "/api/app/inbox"), ("POST", "/api/studio/hermes/chat"),
                                     ("POST", "/api/hermes/jarvis/turn"),
                                     ("GET", "/api/jarvis/ws"), ("GET", "/api/jarvis/settings"),  # DGX-2655
                                     ("POST", "/api/jarvis/settings")):
                    with self.subTest(f"{method} {path} en {host} desde {ip}"):
                        self.assertIn(("sso-chain", "keycloak"), _cadena(_gana(rutas, host, ip, method, path)))

    def test_misma_cadena_de_middlewares_que_dgx(self):
        """Lo que en dgx va tras sso-chain va tras sso-chain en jarvis; lo abierto, abierto en los dos.

        Sobre el mismo service en los dos hosts (el backend compartido dgx-dashboard-ui, o el
        edge-static-server de /api/interno) la cadena ganadora debe ser idéntica. Donde dgx enruta a un
        service propio (/api/messages → dgx-messages, regla 460) se exige que los dos hosts lleven la
        identidad de Dani y ninguno sso-chain: la paridad es de protección, no de enrutado."""
        for caso, ruta_j, ruta_d in self._peticiones():
            with self.subTest(caso):
                self.assertIsNotNone(ruta_j, caso)
                self.assertIsNotNone(ruta_d, caso)
                if ruta_j.get("services") == ruta_d.get("services"):
                    self.assertEqual(_cadena(ruta_j), _cadena(ruta_d),
                                     f"{caso}: jarvis y dgx no sirven la misma cadena")
                else:
                    for ruta in (ruta_j, ruta_d):
                        self.assertIn(("dgx-lan-identidad-dani", "traefik-lan"), _cadena(ruta), caso)
                        self.assertNotIn(("sso-chain", "keycloak"), _cadena(ruta), caso)

    def test_lecturas_del_hallazgo_van_tras_sso_desde_casa(self):
        """DGX-829 las puso tras sso-chain; DGX-1314 las bajó a la estampa; DGX-1539 (Dani, 12-11)
        las sube de nuevo: GET /api/company/control devuelve `puede_operar` y este backend solo lo
        lee del Bearer (DGX-807) — con la estampa sale false para todos y el configurador se apaga."""
        rutas = _rutas(*JARVIS[:2])
        for ip in DE_CASA:
            for path in ("/api/company/control", "/api/litellm/keys"):
                with self.subTest(f"{path} desde {ip}"):
                    cadena = _cadena(_gana(rutas, JARVIS[2], ip, "GET", path))
                    self.assertEqual(cadena, [("dgx-strip-identity-headers", "traefik-lan"),
                                              ("sso-chain", "keycloak"),
                                              ("dgx-edge-proof", "traefik-lan")])

    def test_escrituras_van_tras_sso_chain(self):
        """DGX-1575: la paridad no basta — DGX-1449 dejó /api/kiosco/vista y /api/kiosco/escritorio
        fuera de la 350 en los dos hosts (cayían en la 300 abierta) y el contrato pasó igual porque
        solo comparaba cadenas entre hosts. El backend exige prueba de borde + /edani-admins
        (guarda_cluster) en TODAS las ESCRITURAS: sin sso-chain no hay Bearer y el panel no puede
        escribir nunca desde casa/tailnet. Estas rutas deben ganar con sso-chain en los dos hosts."""
        rutas_j = _rutas(*JARVIS[:2])
        rutas_d = _rutas(*DGX[:2])
        for ip in DE_CASA:
            for method, path in ESCRITURAS:
                for rutas, host in ((rutas_j, JARVIS[2]), (rutas_d, DGX[2])):
                    with self.subTest(f"{method} {path} en {host} desde {ip}"):
                        cadena = _cadena(_gana(rutas, host, ip, method, path))
                        self.assertIn(("sso-chain", "keycloak"), cadena,
                                      f"{method} {path} no va tras sso-chain en {host}")

    def test_el_hud_sigue_sin_sesion(self):
        """El HUD de jarvis (la 400) es lo único propio del host: sigue abierto, con strip y prueba."""
        rutas = _rutas(*JARVIS[:2])
        for path in ("/", "/jarvis", "/jarvis.html"):
            with self.subTest(path):
                ruta = _gana(rutas, JARVIS[2], "192.168.50.23", "GET", path)
                self.assertEqual(ruta.get("priority"), 400)
                self.assertNotIn(("sso-chain", "keycloak"), _cadena(ruta))


if __name__ == "__main__":
    unittest.main()
