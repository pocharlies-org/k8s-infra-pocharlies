# Rollout de la auditoría del apiserver k3s (INFRA-1735)

Activa `kube-apiserver-arg` de auditoría (política Metadata, logs en el nodo
con rotación acotada) en `ks5-cp-1`, `ks5-cp-2` y `ks5-cp-3`. k3s necesita
reinicio para cargar el config (guía de hardening de k3s); el rol **no lleva
handler de reinicio**: el reinicio es deliberado, de uno en uno, con puerta de
salud antes y después. Nunca dos servidores en curso.

Fuente: `ansible/roles/k3s_control_plane` (`files/audit.yaml`,
`defaults/main.yml`, `tasks/config.yml`, `templates/config.yaml.j2`).
Contract test: `tests/test_k3s_apiserver_audit_contract.py`.

El reinicio lo produce el handler `Restart k3s after config change` (SC-5907)
con `playbooks/apply-k3s-config.yml`: `serial: 1`, `any_errors_fatal`,
`flush_handlers` y espera de nodo Ready antes del siguiente. Nunca dos
servidores a la vez. El runbook añade la puerta de salud **previa** y la
comprobación **posterior** por nodo.

## Techo de disco y preflight (C5)

`k3s_audit_log_maxsize=100` MiB × (`k3s_audit_log_maxbackup=150` + fichero
vivo) = **15100 MiB** de máximo + **1024 MiB** de margen = **16124 MiB**
(`k3s_audit_required_mb`). El número de backups viene del consumo real medido
tras activar la auditoría (INFRA-1735, 2026-12-14): ks5-cp-1 ~15 GiB/día,
ks5-cp-2 ~8, ks5-cp-3 ~3; con 150 backups el nodo peor guarda ≥ 24 h de
historial y el techo cabe con holgura en los tres (libre medido: 511/218/327 GiB). El rol mide `df --output=avail -m` sobre
`/var/lib/rancher/k3s/server/logs` y **falla el nodo** si el espacio libre no
cabe con holgura. ks5-cp-3 ya venía apurado (INFRA-1729): si el preflight lo
para, primero se libera espacio (o se baja la rotación en
`defaults/main.yml`, mismo PR) y después se sigue.

## Orden del rol (C4)

`tasks/main.yml` escribe, en este orden y antes del config: directorio de
logs (`0700`, k3s no lo crea) → política `audit.yaml` → comprobación
`stat` de que existe y es legible → preflight de disco. Solo entonces
`Write k3s server config` mete los argumentos. Un nodo sin política legible
nunca recibe los argumentos: el `assert` corta el play antes.

## Antes de empezar

Desde el host de control de Ansible (ver `docs/runbook.md` para el origen del
token):

```bash
export K3S_TOKEN=...            # mismo del bootstrap KS-5
export K3S_JOIN_SERVER_IP=k8s.lan.e-dani.com   # ver cabecera de playbooks/apply-k3s-config.yml
```

## Rollout (un nodo, luego el siguiente)

Para cada nodo N ∈ {ks5-cp-1, ks5-cp-2, ks5-cp-3}, **completo antes de
empezar el siguiente**:

1. **Puerta de salud previa** (desde otro cp):

   ```bash
   sudo k3s kubectl get nodes                      # todos Ready
   sudo k3s kubectl get --raw=/readyz              # ok (incluye salud de etcd)
   ```

   Repetir `get --raw=/readyz` en los **otros dos** servidores (cada uno por
   su localhost confirma que ve quórum). Si algo no está Ready/sano, parar.

2. **Backup del config en el nodo** (para el rollback):

   ```bash
   sudo cp /etc/rancher/k3s/config.yaml /root/config.yaml.pre-audit.bak
   ```

3. **Aplicar el nodo** (dir 700 + política + comprobaciones + preflight +
   config con los args; el handler reinicia k3s y el playbook espera nodo
   Ready antes de salir — un nodo por invocación):

   ```bash
   cd ansible   # K3S_TOKEN y K3S_JOIN_SERVER_IP exportados arriba
   ansible-playbook -i inventory/ks5-tailscale.ini \
     playbooks/apply-k3s-config.yml --limit <N>
   ```

   El play corta antes de escribir el config si la política no es legible o
   el preflight de disco no ve hueco (C4/C5). Si falla tras escribir el
   config y el nodo no queda Ready, `any_errors_fatal` para el play: los
   otros nodos no se tocan → rollback del nodo (abajo) y **parar**.

4. **Puerta de salud posterior** (en el nodo reiniciado y desde fuera):

   ```bash
   systemctl is-active k3s                                   # active
   sudo k3s kubectl get --raw=/readyz                        # ok
   sudo k3s kubectl get nodes                                # todos Ready otra vez
   sudo k3s kubectl get pods -A --field-selector spec.nodeName=<N>   # sin stuck
   sudo ls -l /var/lib/rancher/k3s/server/logs/audit.log     # log escribiéndose (0600 bajo dir 0700)
   ```

   Pods montando volumen Longhorn que queden `Running 0/1 Ready` con
   "no Pending workload pods": es el bug conocido
   (`docs/runbook-longhorn-zombie-pods-k3s-restart.md`); recrear el pod.

5. Nodo Ready y pods sanos → siguiente nodo, empezando por la puerta previa (1).
   Si el apiserver del nodo **no arranca** → rollback del nodo (abajo) y **parar
   el rollout**: no empezar el siguiente nodo hasta entender la causa.

## Rollback (por nodo)

1. En el nodo: retirar los argumentos del config.

   ```bash
   sudo cp /root/config.yaml.pre-audit.bak /etc/rancher/k3s/config.yaml
   sudo systemctl daemon-reload && sudo systemctl restart k3s.service
   ```

   (Sin backup: editar `/etc/rancher/k3s/config.yaml` y borrar el bloque
   `kube-apiserver-arg` de auditoría. La política y el directorio pueden
   quedarse: sin los argumentos el apiserver no los lee.)
2. `sudo k3s kubectl get --raw=/readyz` → `ok` y `get nodes` todos Ready.
3. Permanente en el repo: `git revert` del commit del rol, PR, y re-ejecutar
   el playbook en los nodos ya hechos para retirar los args del config.

## Verificación tras el despliegue (C2, C6, C7)

**Nunca sobre un PVC real.** Namespace y cuenta de servicio de prueba, PVC de
1 GiB propio, borrado sintético:

```bash
NS=audit-smoke-infra1735
sudo k3s kubectl create ns $NS
sudo k3s kubectl -n $NS create sa audit-smoke
sudo k3s kubectl -n $NS create role pvc-deleter --verb=delete --resource=persistentvolumeclaims
sudo k3s kubectl -n $NS create rolebinding audit-smoke --role=pvc-deleter \
  --serviceaccount=$NS:audit-smoke
TOKEN=$(sudo k3s kubectl -n $NS create token audit-smoke --duration=10m)
SERVER=$(sudo k3s kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')
kubectl --server=$SERVER --token=$TOKEN -n $NS apply -f - <<'EOF'
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: audit-smoke
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: longhorn
  resources: { requests: { storage: 1Gi } }
EOF
kubectl --server=$SERVER --token=$TOKEN -n $NS delete pvc audit-smoke
```

El request cae en el apiserver del nodo que conteste: buscar la línea en los
tres nodos (C2: identidad, hora e IP de origen):

```bash
sudo grep audit-smoke /var/lib/rancher/k3s/server/logs/audit.log
```

La línea debe llevar `"user":{"username":"system:serviceaccount:audit-smoke-infra1735:audit-smoke"}`,
`"requestReceivedTimestamp"` y `"sourceIPs"`. **C6**: la misma línea no trae
`requestObject`/`responseObject` (nivel Metadata), y
`stat -c '%a %n' /var/lib/rancher/k3s/server/logs /var/lib/rancher/k3s/server/logs/audit.log`
da `700`/`600`.

**C7 (24 h después, por nodo)**: `sudo du -sm /var/lib/rancher/k3s/server/logs`
con la hora; si se aleja de "unos GB/día", ajustar la rotación en
`defaults/main.yml` (mismo PR).

Limpieza: `sudo k3s kubectl delete ns $NS`.
