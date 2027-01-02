"""DGX-809: qué ruta del backend del panel exige sesión cuando se llega desde LAN, tailnet o un pod.

Security H-2 (DGX-799): POST /api/activity/power, /api/llm/uncensored y /api/litellm/opencode/reload
llegaban al backend sin sesión por el bypass de ClientIP. POST /api/activity/claude/refresh se queda
abierto (F1 de security sobre la PR #277: lo llama sin sesión la extensión vscode-claude-cuenta del x86).
Security S1 (DGX-800): /api/secretaria entera y la página /despacho-secretaria igual, salvo
POST /api/secretaria/despacho[/<perfil>]/escalar (máquina a máquina con HMAC V2).

El test no busca cadenas: evalúa las reglas de Traefik v3 de cada IngressRoute que sirve el backend
con bypass (dgx y s3 en LAN y edge, y jarvis en LAN) para una petición concreta, elige la de más
prioridad que casa, como Traefik, y mira su cadena de middlewares. Así cubre el método, la negación
de /escalar y que las lecturas que la app usa sin sesión siguen abiertas POR LA LAN.
Toda cadena acaba en dgx-edge-proof (DGX-729): la prueba de borde va en cada ruta al dashboard.
DGX-1314 (Dani, 27-10): en el Traefik de LAN no hay SSO, LAN = Dani: desde casa TODO cae en la
cadena LAN_DANI (su identidad estampada + prueba).
DGX-1539 (Dani, 12-11): lo que autoriza con el JWT vuelve a sso-chain también desde casa (400/350,
como antes de DGX-1314): sin Bearer `puede_operar` sale false para todos y el configurador se apaga.
Los POST del quiosco web (DGX-1575) suben también a la 350: el backend los protege con
ESCRITURA_CLUSTER (JWT /edani-admins, como el mando dgx3 web) y en el bypass siempre daban 403;
sus variantes /machine con HMAC siguen abiertas (así estaban antes de DGX-1314).
DGX-809 (spec PM 04-11): en el borde ya no hay bypass de casa (fuera la 200 de dgx/s3 y las
400/300 de jarvis): una IP de casa que llama al borde es tratada como externa (100.64.0.0/10 =
tailnet y CGNAT, DGX-1429) y TODO pide sso-chain, incluidas las lecturas y las máquinas con HMAC,
que en casa entran por AdGuard → traefik-lan o por el Service interno.
"""
import pathlib
import unittest

from tests.traefik_rules import gana as _gana, rutas as _rutas_compartidas

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _rutas(fichero, nombre):
    return _rutas_compartidas(ROOT, fichero, nombre)

# (fichero, IngressRoute, hosts, namespace de dgx-strip-identity-headers)
RUTAS = (
    ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-dashboard-public-host",
     ("dgx.e-dani.com", "dgx.lan.e-dani.com"), "traefik-lan"),
    ("networking/traefik-lan/dgx-public-host-lan.yaml", "lan-dgx-s3-media-public-host",
     ("s3.e-dani.com",), "traefik-lan"),
    ("networking/traefik-edge/dgx-dashboard-public.yaml", "edge-dgx-dashboard-public",
     ("dgx.e-dani.com",), "traefik-edge"),
    ("networking/traefik-edge/s3-media-public.yaml", "edge-dgx-s3-media-public",
     ("s3.e-dani.com",), "traefik-edge"),
    ("networking/traefik-lan/public-panels-lan.yaml", "lan-jarvis-public-host",
     ("jarvis.e-dani.com",), "traefik-lan"),
)
# Los orígenes del bypass de la 300.
DE_CASA = ("100.101.102.103", "10.42.3.4")  # tailnet y pod; la red de casa, en test_dgx_lan_operador_contract.py
PERFILES = ("secretaria", "secretaria-dani", "secretaria-leila", "secretaria-casa")

ESCRITURAS = [("POST", p) for p in ("/api/activity/power", "/api/llm/uncensored",
                                     "/api/llm/dgx3/mode",
                                     # DGX-2254: el selector de los tres modos de los Sparks (ESCRITURA_CLUSTER), lo
                                     # cubre PathPrefix(/api/cluster/) tras sso-chain (nota-security-cluster-modo.md C-5).
                                     "/api/cluster/mode",
                                     # DGX-1575: el quiosco web escribe el ConfigMap kiosco y el backend
                                     # lo protege con ESCRITURA_CLUSTER (JWT /edani-admins) — como el mando
                                     # dgx3 web, va tras sso-chain también por casa; solo sus /machine (HMAC)
                                     # se quedan abiertas. En el bypass el guarda siempre respondía 403.
                                     "/api/kiosco/vista", "/api/kiosco/escritorio",
                                     # DGX-2031: el panel abre la sesión de Orca desde el navegador (el Watch
                                     # de Dani); el backend la protege con ESCRITURA_CLUSTER (JWT /edani-admins)
                                     # — sin sso-chain no hay Bearer y el guarda siempre daría 403.
                                     "/api/orca/sesion",
                                     "/api/estudio/higgsfield/conectar", "/api/estudio/higgsfield/desconectar",  # DGX-2378: OAuth de Higgsfield (ESCRITURA_CLUSTER), como /api/orca/sesion.
                                     # DGX-1950 P1.1: «Ejecutar ahora» de /crontab y «Reiniciar» de
                                     # /connectors (dgx-infra #2498) crean Jobs / reinician deployments con
                                     # kubectl y el backend las protege con ESCRITURA_CLUSTER (JWT
                                     # /edani-admins) — sin sso-chain por casa no llega el Bearer y el
                                     # guarda siempre daba 403 «sin el grupo /edani-admins» (qa, 08-12).
                                     "/api/cron/run", "/api/connectors/restart/telegram-sync",
                                     # DGX-1951 P2.4: cron/run-reported también lleva ESCRITURA_CLUSTER
                                     # (guarda dictada por security en DGX-1603 §4); Path exacto, no prefijo.
                                     "/api/cron/run-reported")] + [
    # DGX-2276: el interruptor de los workers Mac del mapa (PUT /api/mac-workers/<mac>),
    # /company-operator por identidad del panel; sin sso-chain no llega la identidad.
    ("GET", "/api/mac-workers"), ("PUT", "/api/mac-workers/mac-casa")]
# Los POST del quiosco van en la lista de abiertos por casa (no estaban en la 350 pre-DGX-1314).
SECRETARIA = [
    ("GET", "/despacho-secretaria"),
    ("GET", "/api/secretaria/despacho/temas"),
    ("GET", "/api/secretaria/despacho/resumen"),
    ("GET", "/api/secretaria/despacho/temas/resolver"),
    ("POST", "/api/secretaria/despacho/chat"),
    ("GET", "/api/secretaria/despacho/acciones"),
    ("POST", "/api/secretaria/despacho/acciones"),
    ("POST", "/api/secretaria/despacho/acciones/ACC-1/sesion/ver"),
    ("POST", "/api/secretaria/despacho/acciones/ACC-1/respuesta"),
    # «acciones» no es un perfil: la excepción de /escalar no la cubre.
    ("POST", "/api/secretaria/despacho/acciones/escalar"),
] + [m_p for perfil in PERFILES for m_p in (
    ("GET", f"/api/secretaria/despacho/{perfil}/temas"),
    ("GET", f"/api/secretaria/despacho/{perfil}/temas/sid-1/mensajes"),
    ("PATCH", f"/api/secretaria/despacho/{perfil}/temas/sid-1"),
    ("DELETE", f"/api/secretaria/despacho/{perfil}/temas/sid-1"),
    ("POST", f"/api/secretaria/despacho/{perfil}/adjuntos"),
)]
# INFRA-832 (#280): POST block/unblock de background-consumers tras SSO en las tres IngressRoute que
# tocó (dgx en LAN y edge, s3 en LAN); su GET sigue abierto. Aquí para que un merge no las pierda.
INFRA_832 = ("lan-dgx-dashboard-public-host", "lan-dgx-s3-media-public-host", "edge-dgx-dashboard-public")
BACKGROUND_CONSUMERS = [("POST", f"/api/litellm/background-consumers/aurora-rca/{a}") for a in ("block", "unblock")]
ESCALAR = [("POST", "/api/secretaria/despacho/escalar")] + [
    ("POST", f"/api/secretaria/despacho/{perfil}/escalar") for perfil in PERFILES]

# Lo que se usa sin sesión desde casa y DGX-809 no toca: los GET de las escrituras (A4, A9, A10 de
# nota-security-escrituras-app.md), POST /api/activity/claude/refresh (F1) y las rutas abiertas de
# services/dashboard/tests/fixtures/app_endpoints.json de dgx-infra (master 8f0605ec). Las del
# fixture que ya iban tras SSO (/api/company, /api/claude-sessions, /api/messages…) no están.
LECTURAS_ABIERTAS = [("GET", p) for p in (
    "/api/llm/uncensored", "/api/activity", "/api/activity/stream", "/api/activity/claude",
    "/api/alibaba/accounts", "/api/alibaba/catalog", "/api/alibaba/quota",
    "/api/alibaba/uso-clase", "/api/app/build", "/api/app/screens", "/api/app/screens/inferencia",
    "/api/cluster/llm/resident-profile", "/api/compute/batch", "/api/compute/mode",
    "/api/llm/dgx3/mode",  # DGX-1054: el GET del mando sigue abierto
    "/api/creative/images", "/api/creative/jobs", "/api/hud/jarvis", "/api/image/queue-size",
    "/api/inference/traffic", "/api/inference/traffic/alibaba", "/api/jarvis/latency",
    "/api/litellm/consumers", "/api/litellm/openrouter/account", "/api/litellm/uso-perfiles",
    "/api/litellm/models", "/api/llm/company", "/api/llm/hold-preguntas", "/api/llm/live",
    "/api/llm/refusal-rates", "/api/llm/refusal-rates/series", "/api/llm/series", "/api/llm/sessions",
    "/api/pages", "/api/kiosco/state", "/api/service-health", "/api/studio/gallery",
    "/api/litellm/background-consumers",  # INFRA-832: el GET sigue abierto
)] + [("POST", "/api/alarma/estado"), ("POST", "/api/pagos/x"),  # máquina con HMAC: siguen abiertas
      ("POST", "/api/llm/dgx3/mode/machine"),  # DGX-1095: la ventana de dgx3 sin navegador (HMAC V2); el web, tras SSO
      ("POST", "/api/llm/codex/cuentas/machine"),  # DGX-2257: cuenta y topes de Codex sin navegador (HMAC V2 clase claude); el web, tras SSO
      ("POST", "/api/ajustes/machine"),  # DGX-2500: ajustes de Inferencia sin navegador (HMAC V2 clase claude); los web, tras SSO
      ("POST", "/api/llm/dgx3/mode/orden"), ("GET", "/api/llm/dgx3/mode/orden/d3o_x"),  # DGX-1621: Hermes pide, Dani toca dos veces (HMAC V2 clase hermes)
      ("POST", "/api/kiosco/vista/machine"),
      ("POST", "/api/kiosco/observed/machine"),
      ("POST", "/api/kiosco/escritorio/machine"),  # DGX-1449: el puente garagepi confirma el escritorio (HMAC V2)
      ("POST", "/api/arreglar/keep"),  # DGX-1751: el RCA de Aurora, firmado por synapse-adapter-supervisor (HMAC V2 clase synapse); el botón va por /api/arreglar/auditoria, tras SSO
      ("POST", "/api/alertas"), ("GET", "/api/alertas/a_x/imagen"),  # DGX-1628: alerta urgente (firma de máquina) y su imagen (clave k)
      ("POST", "/api/activity/claude/refresh"),  # F1: extensión vscode-claude-cuenta, sin sesión
      ("POST", "/api/creative/cine/producciones"),  # DGX-1700: alta de producción OpenMontage (HMAC V2 clase studio); el navegador va por /api/cine, tras SSO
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
      ("POST", "/api/creative/cine/producciones/huerto-1a2b/pregunta")]  # DGX-1780: la pregunta del director a Dani (HMAC V2 clase studio)


LAN_DANI = [("dgx-lan-identidad-dani", "traefik-lan"), ("dgx-edge-proof", "traefik-lan")]
# DGX-2754 F7 (arreglo Tailscale): la web por la tailnet lee LiteLLM (GET/HEAD) con identidad vacía.
LECTOR_TAILNET = [("dgx-strip-identity-headers", "traefik-lan"),
                  ("dgx-lan-identidad-dani", "traefik-lan"),
                  ("dgx-tailnet-lector", "traefik-lan"),
                  ("dgx-edge-proof", "traefik-lan")]


class SecretariaYEscriturasTrasSSO(unittest.TestCase):
    def _cada_peticion(self, peticiones, ips=DE_CASA, solo=None):
        for fichero, nombre, hosts, ns in RUTAS:
            if solo and nombre not in solo:
                continue
            rutas = _rutas(fichero, nombre)
            for host in hosts:
                for ip in ips:
                    for method, path in peticiones:
                        ruta = _gana(rutas, host, ip, method, path)
                        yield f"{nombre} {host} {ip} {method} {path}", ruta, ns

    def _cadena(self, ruta):
        return [(m["name"], m.get("namespace", "")) for m in (ruta or {}).get("middlewares", [])]

    def test_escrituras_y_secretaria_exigen_sesion_desde_casa(self):
        for caso, ruta, ns in [*self._cada_peticion(ESCRITURAS + SECRETARIA),
                               *self._cada_peticion(BACKGROUND_CONSUMERS, solo=INFRA_832)]:
            with self.subTest(caso):
                self.assertIsNotNone(ruta, caso)
                esperada = [("dgx-strip-identity-headers", ns), ("sso-chain", "keycloak"), ("dgx-edge-proof", ns)]
                self.assertEqual(self._cadena(ruta), esperada,
                                 f"{caso}: DGX-1539 — lo que autoriza con el JWT va tras sso-chain también por casa")

    def _esperada(self, ns):
        # LAN = Dani (DGX-1314); borde = sso-chain para todo, también con IP de casa (DGX-809).
        if ns == "traefik-lan":
            return LAN_DANI
        return [("dgx-strip-identity-headers", ns), ("sso-chain", "keycloak"), ("dgx-edge-proof", ns)]

    def test_escalar_de_maquina_abierta_en_lan_y_tras_sso_en_el_borde(self):
        for caso, ruta, ns in self._cada_peticion(ESCALAR):
            with self.subTest(caso):
                self.assertEqual(self._cadena(ruta), self._esperada(ns), caso)

    def test_lecturas_de_la_app_abiertas_en_lan_y_tras_sso_en_el_borde(self):
        for caso, ruta, ns in self._cada_peticion(LECTURAS_ABIERTAS):
            _nombre, host, ip, method, path = caso.split(" ")
            if ns == "traefik-lan" and ip == "100.101.102.103" and host != "s3.e-dani.com" \
                    and method == "GET" and path.startswith("/api/litellm/"):
                esperada = LECTOR_TAILNET  # DGX-2754 F7: lecturas de LiteLLM por Tailscale
            else:
                esperada = self._esperada(ns)
            with self.subTest(caso):
                self.assertEqual(self._cadena(ruta), esperada, caso)

    def test_desde_fuera_todo_sigue_tras_sso(self):
        """Por el edge, desde una IP pública, todo va a la regla 100 (sso-chain), /escalar incluida."""
        for fichero, nombre, hosts, ns in RUTAS:
            if "traefik-edge" not in fichero:
                continue
            rutas = _rutas(fichero, nombre)
            for method, path in ESCRITURAS + BACKGROUND_CONSUMERS + SECRETARIA + ESCALAR + LECTURAS_ABIERTAS:
                with self.subTest(f"{nombre} {method} {path}"):
                    ruta = _gana(rutas, hosts[0], "203.0.113.9", method, path)
                    self.assertEqual(ruta.get("priority"), 100)
                    self.assertIn(("sso-chain", "keycloak"), self._cadena(ruta))


if __name__ == "__main__":
    unittest.main()
