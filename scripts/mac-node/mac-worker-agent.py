#!/usr/bin/env python3
"""DGX-2276: enciende y apaga el worker de este Mac desde el mapa del dashboard.

Vigila la clave `desired` del ConfigMap `control-nexus/mac-workers` (watch de kubectl, sin sondeo) y aplica
el valor de `workers.<mac>.enabled`:
  true  -> enable + bootstrap del LaunchAgent `com.e-dani.colima-k3s` (arranca la VM Colima del nodo k3s)
  false -> disable + bootout del LaunchAgent, `colima stop k3s` y, con la VM ya parada, borra el Node de este
           Mac (DGX-2328: apagado = sin nodo; un Node NotReady contaba como caído en la salud y en Keep). Al
           encender, el k3s agent lo registra de nuevo con los labels y el taint de su config.yaml.
Sin entrada para este Mac no toca nada. Uso: /usr/bin/python3 -I mac-worker-agent.py --mac mac-casa
"""
import argparse
import json
import os
import subprocess
import sys
import time

LABEL = "com.e-dani.colima-k3s"
PERFIL = "k3s"
HOME = os.path.expanduser("~")
KUBECONFIG = os.path.join(HOME, ".config", "mac-worker-agent", "kubeconfig")
KUBECTL = "/opt/homebrew/bin/kubectl"
COLIMA = "/opt/homebrew/bin/colima"
PLIST = os.path.join(HOME, "Library", "LaunchAgents", LABEL + ".plist")
NS, CM = "control-nexus", "mac-workers"
PLANTILLA = '{{index .data "desired"}}{{"\\n"}}'


def log(msg):
    print(time.strftime("%Y-%m-%dT%H:%M:%S") + " " + msg, flush=True)


def run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=240).returncode
    except Exception as e:
        log("error ejecutando %s: %s" % (" ".join(args), e))
        return 1


def colima_arriba():
    return run([COLIMA, "status", PERFIL]) == 0


def enciende(uid):
    run(["launchctl", "enable", "gui/%d/%s" % (uid, LABEL)])
    rc = run(["launchctl", "bootstrap", "gui/%d" % uid, PLIST])
    if rc != 0 and run(["launchctl", "print", "gui/%d/%s" % (uid, LABEL)]) != 0:
        # el LaunchAgent no quedó cargado: arranca la VM directamente
        run([COLIMA, "start", PERFIL])
    log("worker encendido (colima %s)" % PERFIL)


def apaga(uid, mac, kubeconfig):
    run(["launchctl", "disable", "gui/%d/%s" % (uid, LABEL)])
    run(["launchctl", "bootout", "gui/%d/%s" % (uid, LABEL)])
    if colima_arriba():
        run([COLIMA, "stop", PERFIL])
    if colima_arriba():
        log("la VM sigue arriba tras colima stop: el nodo %s se queda" % mac)
        return
    try:
        p = subprocess.run([KUBECTL, "--kubeconfig", kubeconfig, "delete", "node", mac, "--ignore-not-found"],
                           capture_output=True, text=True, timeout=60)
        nodo = "borrado" if p.returncode == 0 else "NO borrado: " + (p.stderr.strip() or "rc=%d" % p.returncode)
    except Exception as e:
        nodo = "NO borrado: %s" % e
    log("worker apagado (colima %s); nodo %s %s" % (PERFIL, mac, nodo))


def aplica(raw, mac, uid, aplicado, kubeconfig):
    try:
        datos = json.loads(raw)
        w = (datos.get("workers") or {}).get(mac) if isinstance(datos, dict) else None
    except ValueError:
        return aplicado
    if not isinstance(w, dict) or not isinstance(w.get("enabled"), bool):
        return aplicado
    if aplicado == w["enabled"]:
        return aplicado
    log("deseado %s=%s" % (mac, w["enabled"]))
    if w["enabled"]:
        enciende(uid)
    else:
        apaga(uid, mac, kubeconfig)
    return w["enabled"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mac", required=True, choices=["mac-casa", "mac-air", "mac-cb"])
    ap.add_argument("--kubeconfig", default=KUBECONFIG)
    ap.add_argument("--una-vez", action="store_true", help="aplica el deseado actual y sale")
    a = ap.parse_args()
    uid = os.getuid()
    cmd = [KUBECTL, "--kubeconfig", a.kubeconfig, "get", "configmap", CM, "-n", NS, "-o", "go-template=" + PLANTILLA]
    if not a.una_vez:
        cmd.append("--watch")
    aplicado = None
    while True:
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
            for linea in p.stdout:
                linea = linea.strip()
                if linea:
                    aplicado = aplica(linea, a.mac, uid, aplicado, a.kubeconfig)
            p.wait()
            if a.una_vez:
                return 0 if p.returncode == 0 else 1
            log("watch cerrado (rc=%s); reconectando" % p.returncode)
        except Exception as e:
            log("watch falló: %s" % e)
            if a.una_vez:
                return 1
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
