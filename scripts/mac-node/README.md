# MacBooks como nodos k3s (INFRA-1794)

`join-mac.sh <ssh-host> <nodo> <cpu> <mem-GiB> <disco-GiB>` deja un Mac unido al cluster:

1. Colima (perfil `k3s`, `--vm-type vz`) con el tamaño dado: es el tope de lo que el cluster puede usar del Mac.
   El disco es disperso (tope, no reserva).
2. Tailscale dentro de la VM con una auth key de un uso y `tag:k8s` (`../ts_mint_authkey.py`).
3. `k3s agent` de la misma version que los servers, `node-ip` de Tailscale, `flannel-iface tailscale0`,
   `data-dir` en el disco de datos, label `dedicated=mac` y taint `dedicated=mac:NoSchedule` (`vm-setup.sh`).
4. `k3s-mac-mounts` (ExecStartPre del agente, `10-colima.conf`): monta `/var/lib/kubelet` y
   `/opt/local-path-provisioner` sobre el disco de datos; si aun no esta montado, falla y systemd reintenta.
5. LaunchAgent `com.e-dani.colima-k3s` arranca la VM al iniciar sesion y la relanza si muere.
6. `registries.sh <ssh-host>`: el `registries.yaml` de Harbor de los nodos de OVH (espejo al borde publico y robot de
   pull de 1Password por `op-secret`), dentro de la VM; reinicia el agente solo si cambio. Rotar el robot = relanzarlo.

Altas hechas el 15-12-2026: `mbpro mac-casa 8 16 100`, `mbair mac-air 4 6 40`, `mbcb mac-cb 4 8 30`.
Que corre en ellos lo decide la ClusterPolicy `mac-dedicated-only` (`platform/kyverno/policies.yaml`).
