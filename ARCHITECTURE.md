# ARCHITECTURE.md — k8s-infra-pocharlies

> Infraestructura del cluster k3s: networking (Traefik, MetalLB, cert-manager, DNS), plataforma (Harbor, Keycloak,
> Kyverno, CNPG…), Postgres compartido, Ansible/Terraform del plan KS-5 y runbooks. Una de las raíces más
> consumidas del estate. Escrito por `architect` (SC-1426).

## 1. Clientes y versiones

Sin clientes de usuario. Despliega, entre otras, estas Applications de ArgoCD (todas desde este repo, tronco **`main`**, sync
automático `prune: false`, `selfHeal: true`):

| Application | fuente | versión | notas |
|---|---|---|---|
| `k8s-infra` | path `.` (kustomize raíz: cert-manager issuers, CoreDNS, metallb ippool, IngressRoutes de `traefik-lan` y `traefik-edge`, networkpolicies…) | `origin/main` = 5d52ca2 | ~49+ recursos listados en `kustomization.yaml` |
| `keycloak-next` | path `platform/keycloak-next` | `main` | Recursos y hooks PostSync de Keycloak (INFRA-1760) |
| `postgres-shared` | path `databases/postgres-shared` | CNPG | BD compartida (litellm, langfuse, firecrawl, intake…) |
| `traefik-edge` | multi-source: chart `traefik` 40.2.0 (`traefik.github.io/charts`) + values de este repo | 40.2.0 | DaemonSet hostNetwork en sauvage/ks5 |
| `traefik-lan` | ídem, chart `traefik` 40.2.0 | 40.2.0 | LAN `192.168.50.240`; una réplica en `dgx3` (SAI) y otra en `ubuntu` (router de subred de Tailscale) |

## 2. Dependencias, en ambos sentidos

- **Depende de** — `k8s-gitops-pocharlies` (registra las Applications y su CI reutilizable `reusable-ci.yml@ad093437…`),
  charts upstream, Cloudflare/OVH (DNS y servidores KS-5), Tailscale, Vault/1Password (ExternalSecrets), 1Password
  Connect en el propio clúster (`platform/onepassword-connect`; secretos fuera de banda: `op-credentials` en el ns
  `onepassword-connect` y `onepassword-connect-token` en `external-secrets-operator`; imagen en Harbor).
- **Dependen de él** — prácticamente todo: cada host público/LAN nuevo necesita su IngressRoute aquí
  (`networking/traefik-edge/*-public.yaml`, `networking/traefik-lan/*-lan.yaml`; el DaemonSet del edge solo observa un
  allowlist de namespaces, por eso rutas como `langfuse-public.yaml` viven aquí); `k8s-adguard-pocharlies` (rewrites DNS
  de cada host nuevo); Postgres compartido; `platform/keycloak-next` (`ROLES.yaml`, registro de roles consumido por
  AgentGateway).
- Contratos: `platform/keycloak-next/ROLES.yaml` y los `tests/test_*_contract.py` (34 ficheros) fijan roles de
  AgentGateway, firewall del edge, external-dns, Velero…

## 3. Stack

| pieza | versión | para qué | no se usa en su lugar |
|---|---|---|---|
| Traefik (chart) | 40.2.0 | edge + LAN | nginx (retirado) |
| MetalLB, cert-manager, external-dns, external-secrets, Kyverno, Velero, Harbor, CNPG, Keycloak (`keycloak-next`) | por `platform/*`, `networking/*` | plataforma | — |
| Ansible + Terraform OVH + `scripts/ovh_install.py` | — | KS-5 (3 control-plane) y ficheros de nodo en OVH (`/etc/rancher/k3s/registries.yaml`, hardening, Longhorn prereqs) | scripts a mano |
| Python 3.12 + PyYAML 6.0.2 | CI | tests de contrato | — |

## 4. Componentes compartidos

| concepto | pieza canónica | ruta | quién la usa |
|---|---|---|---|
| Rutas públicas del edge | `networking/traefik-edge/<app>-public.yaml` | ídem | todas las apps públicas |
| Índice de artifacts (INFRA-2437) | `networking/traefik-{lan,edge}/artifacts-host-*.yaml`: `parentRefs` después de reescritura y forwardAuth. Solo `X-Artifact-View: admin` devuelve la lectura al portero con sesión y sandbox; el resto pasa sin credenciales al almacén | `tests/test_artifacts_host_route_contract.py` |
| Rutas LAN | `networking/traefik-lan/` (`canonical-hosts-lan.yaml`) | ídem | toda la LAN (+ AdGuard) |
| Postgres compartido | `databases/postgres-shared` | ídem | litellm, langfuse, firecrawl, document-intake, auto-reply, skirmbooks-ui (rol propio `skirmbooks_ui_app` declarado en `spec.managed.roles`, SKIRM-184), hindsight (rol `hindsight`, base con `vector` por el CRD Database, INFRA-940), analisis (rol y base `analisis`, SC-2956 D2; el ExternalSecret lee el item `analisis-db`). Régimen de ociosas (INFRA-1295): `idle_session_timeout=15min` por rol cubierto vía el Job PostSync `postgres-shared-role-settings` (`role-settings.yaml`, con limpieza única del backlog en el despliegue; excluidos y motivo allí), guardia del ocioso más antiguo por rol en `monitoring.yaml` + `idle-sessions-queries.yaml`. Recursos del Cluster `postgres-shared-nvme` (INFRA-2112): memoria request 24 GiB y límite 32 GiB, CPU 1 y 5; cada instancia guarda datos y WAL en el `/dev/md3` de su nodo (878 GB; local-path no aplica los `size` del manifiesto) |
| Catálogo de roles Keycloak | `platform/keycloak-next/ROLES.yaml` | ídem | AgentGateway |
| Tiempos de sesión del realm `edani` (SSO 30 d sin uso / 365 d máx.; offline 30 d sin uso, sin máximo) y `offline_access` de `casa-app` (INFRA-2234) | `platform/keycloak-next/scripts/casa-app-client.sh` (hook PostSync; repone lo que se cambie a mano) | ídem | todos los clientes del realm `edani` |
| Login de una web (un realm de Keycloak por web, siempre separado: norma en `docs/sso-por-app.md`, SC-2822) | `platform/keycloak-sso/realms.yaml` (chart: realm por keycloak-config-cli, oauth2-proxy y `sso-<realm>-chain`) | ídem | cada web con login; `tests/test_keycloak_realm_per_web_contract.py` |
| Bootstrap de los hooks PostSync de Keycloak (trap de limpieza, `fail`, login admin con reintentos, `kget`, líneas no vacías) | `platform/keycloak-next/scripts/kc-admin-common.sh` | ídem | los hooks de keycloak-next; único sitio de estas funciones |
| Reconciliadores de clients de servicio de Keycloak (mapper de audiencia, scope de roles, mint y comprobación exacta del token) | `platform/keycloak-next/scripts/keycloak-reconcile-lib.sh` (carga después de `kc-admin-common.sh`) | ídem | chat-agentgateway, jarvis-echo, correo-agente, agentgateway-chat-mcp, domain-roles |
| Client de servicio dedicado con roles EXACTOS (comprobaciones, scope, concesión, `fullScopeAllowed=false`, token exacto, rollback) | `platform/keycloak-next/scripts/keycloak-scoped-client-lib.sh` (`run_scoped_client`, carga después de `keycloak-reconcile-lib.sh`; la tabla de roles y las guardas quedan en cada script) | ídem | correo-agente-lectura, correo-ejecutor |
| Secretos desde 1Password | ClusterSecretStore `onepassword-connect` sobre 1Password Connect (copia local del vault, sin cupo diario) + ES en `refreshPolicy: OnChange` (Kyverno `externalsecret-onepassword-onchange`) + `onepassword-change-detector` (force-sync de lo que cambió, cada 4 h, en los dos stores; es el adaptador de borde único de una fuente SIN push — SC-5617/INFRA-1552: 1Password no ofrece webhook de cambio de item, su Events API es sondeo con cursor, tier Business y token aparte; ver la cabecera de `change-detector/cronjob.yaml`). Transición: Kyverno `externalsecret-onepassword-to-connect` admite los ES escritos para `onepassword` (`key: ítem/campo`) como de `onepassword-connect` (`key: ítem` + `property`) hasta reescribir los ~30 repos. El store `onepassword` (SDK, cupo de 1000/día de la cuenta) queda para las PushSecret y como respaldo si Kyverno cae. Kyverno `externalsecret-alibaba-plan-only-litellm` (POLICY 8, Enforce, DGX-619/626) deniega al admitir todo ExternalSecret fuera del ns `litellm` cuyo `remoteRef.key`, `dataFrom.extract.key` o `dataFrom.find.name.regexp` apunte a `alibaba-model-studio*`; las claves del Token Plan de Alibaba solo se leen allí, el resto va por el plan-gateway. No ve Secrets creados a mano. Recoger un secreto nuevo o rotado: la regla única es el comentario de `platform/external-secrets/cluster-secret-store-onepassword.yaml` (nuevo = crear el ES; rotado = force-sync de ESE ES o del CES, o el detector; nunca reiniciar ESO ni anotar el store) | `platform/onepassword-connect/`, `platform/external-secrets/`, `platform/kyverno/policies.yaml` | todo ExternalSecret del clúster |
| Secretos in-cluster entre namespaces (sin 1Password, sin cupo) | ClusterSecretStore `kubernetes-control-nexus-pagos`: SA `eso-control-nexus-pagos-reader` (ns `whatsapp-mcp`) + Role/RoleBinding de SOLO `get` por resourceNames sobre `dgx-dashboard-alertas-notificaciones` (ns `control-nexus`) — patrón `kubernetes-cnpg` | `platform/external-secrets/cluster-secret-store-control-nexus-pagos.yaml` | El dispatch de chats de `whatsapp-mcp` (DGX-1999) |
| Secretos in-cluster entre namespaces para el ezviz-gateway (sin 1Password, sin cupo) | ClusterSecretStore `kubernetes-control-nexus-ezviz`: SA `eso-control-nexus-ezviz-reader` (ns `frigate`) + Role/RoleBinding de SOLO `get` por resourceNames sobre `dgx-dashboard-ezviz-control` y `dgx-dashboard-ezviz-puerta` (ns `control-nexus`) — patrón `kubernetes-control-nexus-pagos`; solo el ns `frigate` puede nombrar el store (`conditions`). Contrato en `tests/test_ezviz_control_store_contract.py` | `platform/external-secrets/cluster-secret-store-control-nexus-ezviz.yaml` | ezviz-gateway (ns `frigate`): Bearer del oyente de control y token de la puerta, ambos generados por el dashboard en control-nexus (INFRA-717) |
| `/etc/rancher/k3s/registries.yaml` de los nodos OVH (espejos de Harbor al edge, y `docker.io` por el proxy `cache` de Harbor con Docker Hub de reserva; las 28 apps siguen referenciando `harbor.lan.e-dani.com`: el espejo separa nombre de ruta, ningún prefijo se renombra) | plantilla `ansible/roles/k3s_worker/templates/registries.yaml.j2` (espejo en `k3s_control_plane`), aplicada con `ansible/playbooks/apply-registries.yml` (INFRA-1099). La contraseña del robot nunca está en git: lookup `op read` desde 1Password en el host de control (`op-secret`/Connect, ítem `infra-harbor-k8s-runtime-pull`). Handler reinicia k3s/k3s-agent (el agente solo lee el fichero al arrancar); los nodos de casa quedan fuera por `harbor_registries_enabled`. El mismo playbook fija además en `/etc/hosts` de los nodos del grupo el destino del espejo (`harbor.e-dani.com`) al borde público — bloque marcado `INFRA-1099 harbor-publico`, IPs en `harbor_public_edge_ips` — porque el DNS del tailnet responde la IP de casa también por ese nombre (INFRA-1276); no requiere reinicio | `ansible/roles/k3s_worker/templates/registries.yaml.j2`, `ansible/playbooks/apply-registries.yml`, `docs/runbook-harbor-registries-ovh.md` | k3s/k3s-agent en ks5-cp-1/2/3, sauvage y atlantic |
| Limpieza de pods terminados (sustituye a `sauvage-pod-reaper`, SC-5907; TTL corto INFRA-2489) | Kyverno `job-ttl-default`: todo Job que nace sin `ttlSecondsAfterFinished` recibe TTL y el controlador ttl-after-finished del kcm lo borra con sus pods, liberando su IP de flannel: 600 s (10 min) si es hook de ArgoCD/Helm (el sync de synapse2 lanza ~28 Jobs hook de golpe y sauvage tiene un podCIDR /24 de 254 IPs, que los pods Completed retienen sin contar para `max-pods=200`), 1800 s (30 min) para el resto de Jobs sin tracking de ArgoCD; los Jobs que ArgoCD sincroniza y no son hook quedan fuera (selfHeal los recrearía y volverían a correr). Los Failed de ReplicaSet los recoge el PodGC con `terminated-pod-gc-threshold=200` (por recuento, no por edad), aplicado con `ansible/playbooks/apply-k3s-config.yml` | `platform/kyverno/policies.yaml`, `ansible/roles/k3s_control_plane/templates/config.yaml.j2`; contrato en `tests/test_job_ttl_default_policy_contract.py`, fixtures en `tests/kyverno/job-ttl/` | todo Job y todo pod terminado del clúster (fuera kube-system y kyverno, que el webhook no ve: los acotan sus límites de historial y el PodGC) |
| Limpieza del disco raíz cada 24 h (INFRA-2291) | El kubelet borra las imágenes que ningún contenedor usa desde hace 24 h (`imageMaximumGCAge`; la cuenta se reinicia con el kubelet, así que la primera poda llega 24 h después de aplicar) y recoge contenedores y sandboxes muertos; journald queda acotado (4G; `sauvage` conserva su tope propio de 500M). No toca `/srv`, modelos, caché del LLM ni datos de sesiones. Una imagen podada se vuelve a bajar del registro. `atlantic` solo con `-e node=atlantic` en una ventana de reinicio de Orca. Fuera: los nodos Mac | `ansible/playbooks/node-disk-cleanup.yml`, `ansible/roles/k3s_worker/files/20-image-max-age.conf`, `ansible/roles/log_retention/tasks/journald.yml` | todos los nodos k3s Linux |
| Versión de k3s de los Raspberry Pi (`garagepi-almacen`, `garagepi-oficina`, INFRA-1674) | `k3s_version` de `ansible/group_vars/all.yml` = la del plano de control (un kubelet nunca por delante del apiserver); se converge con `ansible/playbooks/align-k3s-version.yml` (grupo `garage_workers`), que re-ejecuta el instalador con la versión fijada y los node args. Se sube junto con el plano de control | `ansible/playbooks/align-k3s-version.yml`; contrato en `tests/test_k3s_version_contract.py` | `k3s-agent` de los dos Pi |
| Forks de repos públicos en los runners (INFRA-1994) | Hook estándar `ACTIONS_RUNNER_HOOK_JOB_STARTED`: en los scale sets de organización mata el `Runner.Worker` si el PR viene de un fork (salir con error no basta: los pasos `if: always()` correrían). Se suma a «Require approval for all external contributors» de la organización; el grupo `Default` sigue admitiendo repos públicos | `platform/arc/hook-fork.yaml`; montaje en k8s-gitops `infra/arc.yaml`; contrato en `tests/test_arc_fork_hook_contract.py` | `arc-k8s`, `arc-k8s-atlantic`, `arc-k8s-sauvage`, `arc-manifestguard` |
| `singleProcessOOMKill: true` en el kubelet de `ubuntu` y `atlantic` (INFRA-2000): un proceso que agota la memoria muere solo, sin tumbar el contenedor ni las sesiones de Orca | drop-in `ansible/roles/k3s_worker/files/10-single-process-oom-kill.conf` en `kubelet.conf.d/`, aplicado con `ansible/playbooks/kubelet-single-process-oom.yml` (`ubuntu` por defecto; `atlantic` con `-e node=atlantic`, solo en una ventana de reinicio de Orca) | `ansible/playbooks/kubelet-single-process-oom.yml`; contrato en `tests/test_kubelet_single_process_oom_contract.py` | contenedores creados después de reiniciar `k3s-agent` |
| GPU de la RTX 3080 Ti de `ubuntu` (time-slicing de 7 slots sin aislamiento de memoria, SC-6997) solo para sus inquilinos | Kyverno `rtx-gpu-tenants-only` (Enforce, SC-7014): un pod con GPU (`nvidia.com/gpu`, `runtimeClassName: nvidia` o `NVIDIA_VISIBLE_DEVICES`) que puede caer en `ubuntu` solo entra si lo crea su controlador y está en la lista `tenants` (`<ns>/<app>` con su pico de memoria al lado); los DaemonSets de `gpu-operator`/`monitoring` y el `nvidia-cuda-validator` pasan como en `spark-gpu-queue-only`. Entrar en la RTX = PR a esa lista con el pico medido, si la suma cabe en 11,6 (excepción aprobada por Dani el 28-12-2026, INFRA-2313: `llm/stt-turbo` entra aunque la suma de picos llega a ~12,7 GiB, con el riesgo de CUDA OOM aceptado) GiB. Los slots (7, INFRA-2229) se fijan en `k8s-gitops-pocharlies` `infra/gpu-operator/values.yaml` (`deploy/prod`), que es lo que lee ArgoCD, y no reservan VRAM | `platform/kyverno/policies.yaml`; contrato en `tests/test_rtx_gpu_policy_contract.py`, casos en `tests/kyverno/rtx-gpu/` | todo pod con GPU que pueda caer en `ubuntu` |
| Admisión de los pods de la receta de Orca en `orca` (INFRA-1894; condición de security en orca-pods#40) | `platform/kyverno/orca-pods-admission.yaml`: cuatro Kyverno `ValidatingPolicy` (CEL, `Deny`, `failurePolicy: Fail`, `webhookConfiguration.timeoutSeconds: 5`, `autogen` de controladores apagado) en el namespace `orca` para `system:serviceaccount:paseo:orca-atlantic` y `system:serviceaccount:orca:orca-atlantic-pods-daemon`. En CREATE de pods exige etiqueta `app.kubernetes.io/name=orca-pods-workspace`, `serviceAccountName: orca-atlantic-pods-workspace` (o, si su `REPO_URL` es un repo con lectura del clúster y no es auxiliar, la ServiceAccount de ese repo, y entonces solo el contenedor `orca` monta su token, INFRA-1886), `automountServiceAccountToken: false`, Pod Security restricted y Secrets solo de la lista que el chart de orca-pods publica en el ConfigMap no secreto `orca-atlantic-pods-admission` (`<release>-admission`), leído con `resource.Get` (si falta o le faltan claves, deniega): los de instancia, los del proyecto (`REPO_URL` ata `orca-ws-git-<repo>`/`orca-ws-gitw-<repo>` y los fijos), los Jira de la cuenta anotada (y, escritas en la policy, las de los roles que lanza su sesión: el pod de cuenta `maker`, `qa` y `architect`, INFRA-1916; el de cuenta `cto`, `architect`, `maker`, `pm`, `qa` y `security`, INFRA-1886) y los auxiliares. Ningún `secretKeyRef`/`envFrom` nombra un Secret de `jira-secrets`. Admite los pods auxiliares `<nombre>-subir`, `<nombre>-reclamar` (INFRA-1903) y `<nombre>-borrar` de `estado_pod_manifest` (llevan `orca-pods/copia-de` y solo el Secret `orca-atlantic-estado-s3`). En UPDATE/DELETE de pods exige la etiqueta en `oldObject` (y en el resultado del patch); en CONNECT `pods/exec` lee el pod destino con `resource.Get` y exige la misma etiqueta. **Excepción a la condición literal «nunca orca-atlantic-pods-*»**: la lista sale del chart (ConfigMap) e incluye los `orca-atlantic-pods-*` que la receta monta de verdad (`-git`, `-agentgateway`, `-hindsight` y `-jira-<cuenta>`), acotados por proyecto/cuenta y pendientes de la firma de security; el chart mantiene fuera las claves de las Apps de GitHub y cualquier otro `orca-atlantic-pods-*`. `pods/log` no se puede acotar por admisión: `kubectl logs` es un GET, que no pasa por webhooks; queda en el Role `orca-atlantic-pods-workspace-creator` (RBAC). De los volúmenes `projected` admite solo `modelos` (token de una hora sin audiencia y `kube-root-ca.crt`, DGX-2449) y solo en el pod principal. INFRA-1892 (pod del proyecto `k8s`) queda denegado hoy; su ampliación pertenece a esa historia | `platform/kyverno/orca-pods-admission.yaml`; contrato en `tests/test_orca_pods_admission_policy_contract.py`, casos offline en `tests/kyverno/orca-pods/` y prueba de comportamiento tras merge en `tests/kyverno/orca-pods/run-live.sh` (exec, patch y delete con `--as`), más fixture de pod en `atlantic` con disco local de INFRA-1871 | pods creados en `orca` por los dos daemons de Orca; `pods/exec`, `patch` y `delete` de esos pods |
| Secretos y pods de `messages` y `company-crm` (INFRA-1982) | Kyverno `externalsecret-app-namespaces-allowlist` (Enforce): sus ExternalSecret solo piden las claves de su lista por `onepassword`/`onepassword-connect`, sin `dataFrom` ni `sourceRef`; un secreto nuevo de esas apps entra en la lista por PR aquí ANTES de fusionar el de la app. Regla `no-host-access` de `disallow-privileged-containers` (Enforce): sin privilegiados, `capabilities.add`, `hostPath` ni `hostNetwork`/`hostPID`/`hostIPC` | `platform/kyverno/policies.yaml`; `tests/test_app_namespaces_policy_contract.py`, casos en `tests/kyverno/app-namespaces/` | todo ExternalSecret y pod de esos dos namespaces |
| Lectura del clúster de qa (`~/.kube/qa.config`, SA `qa-system/qa`; INFRA-1910) | ClusterRole `qa-read` enumerado: lectura global sin `secrets`, `nodes/proxy`, `pods/exec`, `pods/attach` ni `pods/portforward` (security retira el criterio de SC-2461 que admitía Secrets). Sin `*` en el grupo core; un grupo de API nuevo se añade a la lista o qa recibe `Forbidden`. Crear/borrar pods y PVCs solo en `qa-*` (`qa-efimero-writer`) | `platform/qa-rbac/rbac.yaml`; `tests/test_qa_read_rbac_contract.py` | roles qa y qa-reserva |
| Runbooks | `docs/runbook*.md`, `docs/disaster-recovery.md` | `docs/` | operación |
| Volumen local de un nodo (1 réplica, strict-local, reclaim Delete, WaitForFirstConsumer) | StorageClass longhorn-strict-local | kubernetes/storage/longhorn-strict-local.yaml (listada en kustomization.yaml raíz y en kubernetes/storage/kustomization.yaml) | Frigate (frigate-config y frigate-media en ubuntu, INFRA-701). Sus PVC llevan argocd.argoproj.io/sync-options: Prune=false,Delete=false: borrar el PVC destruye el dato |
| Inventario y grafo regenerables de imágenes propias (INFRA-536) | `docs/images/inventario.json` (7 claves no nulas por propia, no-dato como marcador `sin_dato` dentro del campo) + `docs/images/sizes-baseline.json` (digest → comprimido/descomprimido, línea base del guard de tamaño) + `inventario.md`, `grafo.md`, `grafo.dot`. Regenerados por `scripts/image-inventory.py` y `scripts/image-graph.py` desde las refs reales del clúster (`kubectl` + `crane` + `gh`); no tocar a mano | `docs/images/`, `scripts/image-inventory.py`, `scripts/image-graph.py` | bases comunes (INFRA-1297: consumidores ≥3 por pila), guard de CI (INFRA-1298: `sizes-baseline.json`), imágenes hijas INFRA-537..541; contrato en `tests/test_image_inventory_contract.py` y `tests/test_image_graph_contract.py` |
| Enumeración de pins de Harbor fijados por digest (INFRA-1365/1366) | `scripts/guarda-pins/pins.py`: recorre los repos GitOps listados, extrae los pins `@sha256:` de values/kustomizations/deployments (PyYAML, con fallback de texto crudo para la imagen mínima del Job) y comprueba en Harbor (API de tags anidados, 200 para robots; el listado de artefactos da 403 a robots) si el digest existe y lleva algún tag `keep-<digest12>`. La retención del proyecto `homelab` borra los tags de imágenes fijadas por digest; la convención `keep-` (12 primeros hex del digest del INDEX) los salva. Primitiva CreateTag (POST .../artifacts/{digest}/tags, 201/409 + verify), sin GET+PUT nuevo | `scripts/guarda-pins/pins.py`, `scripts/guarda-pins/migrar.py`, `platform/guarda-pins/` (Job de migración + ExternalSecret `harbor-push` + token GitHub, forma Connect); ConfigMap `guarda-pins` generado en el kustomization raíz desde `scripts/guarda-pins/`; contrato en `tests/test_guarda_pins_contract.py` | `migrar.py` (Job INFRA-1365, retag con credencial de push `harbor-push`); la guarda `guarda.py` (INFRA-1366, alerta, re-taguea no) |
| Lectura del clúster para los pods de sesión de un proyecto (INFRA-1886) | Una ServiceAccount por proyecto en `orca` (sin automount) con Role de solo lectura en el namespace del proyecto (sin Secrets, ConfigMaps, exec ni escritura) y lectura de su Application en `argocd`. Un proyecto nuevo pide firma de security y toca: su fichero y `kustomization.yaml`, `readerAccounts` en `platform/kyverno/orca-pods-admission.yaml`, su sujeto en dgx-infra `k8s/control-nexus/dashboard-model-routing-rbac.yaml` (sin él ese pod pierde `model-routing`, DGX-2449; ningún test lo comprueba) y la asignación de la cuenta en el chart de orca-pods. Con `prune: false`, quitar un proyecto pide borrar sus objetos a mano | `platform/orca-pods-rbac/`; contrato en `tests/test_orca_pods_admission_policy_contract.py` | pods de sesión de `dgx-messages` y `k8s-company-crm-pocharlies`, cuando la receta les asigne la cuenta |

## 5. Cómo se construye aquí

Host nuevo = IngressRoute en `networking/traefik-{edge,lan}/` + línea en `kustomization.yaml` + rewrite en AdGuard + (edge)
`wildcard-cert`/TLS store. **Objeto por URL** (público o LAN, INFRA-1175) = línea en `GATEWAY_ALLOW` del gateway
`objectstore-edge` (repo `k8s-objectstore-edge-pocharlies`; bucket privado en OVH Object Storage) + IngressRoute aquí
con `PathPrefix(/<bucket>/<prefijo>/)` hacia `objectstore-edge-ext:8000` (edge) u `objectstore-edge.objectstore-edge:8000`
(lan), y el middleware que toque (basic auth, SSO, ClientIP). Nunca ACL `public-read` en OVH ni un MinIO: el byte público
en el host de OVH se salta el borde. **Un cambio de naturaleza destructiva** (KS-5, OVH reinstall) exige las confirmaciones
explícitas del README (`CONFIRM_OVH_REINSTALL=…`) y `docs/runbook.md`. `docs/architecture.md` describe el estado
objetivo KS-5; el estado actual lo manda el cluster. StorageClass nueva = fichero en kubernetes/storage/ + línea en el
kustomization.yaml raíz. El kustomization.yaml de kubernetes/storage/ no lo consume ninguna Application (solo
scripts/verify_sauvage_longhorn.sh): un fichero que solo esté ahí no llega al clúster. Ejemplo: longhorn-prod-nvme.yaml
(longhorn-prod-nvme y longhorn-dev) no está en el raíz.

## 6. Tests y validaciones

```sh
python3 -m unittest discover -s tests -p 'test_*.py' -v   # 34 ficheros de contrato
python3 -m unittest discover -s tests -p 'test_keycloak_rbac_*.py' -v
kustomize build .                                           # reusable-ci
```
Nº de casos: **pendiente de medir**.

## 7. CI/CD y despliegue

- `ci.yml`, `duplicados.yml` y el job `ci` de `release.yml` corren en runners de GitHub (`ubuntu-latest`, INFRA-2090:
  repo público, sin secretos con valor ni red de casa). En ARC siguen `release`, el juez de PR, el build de valkey y el
  aviso de fallo (`notify`).
- `ci.yml`: `reusable-ci.yml@ad093437…` + jobs de contrato (reconciliador de roles Keycloak con imagen fijada,
  auditor RBAC, registro `ROLES.yaml`, operabilidad Velero, propiedad de external-dns…), `duplicados.yml`,
  `pr-review.yml`, `release.yml`.
  En el tronco no se cancela la ejecución en marcha; queda como mucho una pendiente, que la fusión siguiente
  sustituye (sale `cancelled`). La tanda de un fallo es `git log <sha del push anterior cuya ejecución de ese
  workflow acabó en success o failure>..<sha que falla>` (INFRA-2082).
- Despliegue: merge a `main` → ArgoCD (`k8s-infra`, `keycloak-next`, `postgres-shared`, `traefik-*`). **Validación en producción**: probar el
  host nuevo extremo a extremo (`curl -I https://<host>` por edge y por LAN) y `kubectl get applications -n argocd`;
  Synced ≠ funcionando. Pendiente de ejecutar.

### Sync por olas y salud de los CronJob (DGX-626)

- `k8s-infra` sincroniza por olas (`argocd.argoproj.io/sync-wave`): la operación solo pasa a la ola siguiente si los recursos
  de las anteriores están sanos. Un CronJob cuyo último Job falla deja la operación `Failed` y **bloquea cualquier cambio de
  una ola posterior**. Caso: la ClusterPolicy `externalsecret-alibaba-plan-only-litellm` (DGX-626) quedó atrapada en la ola 1
  por el detector `keycloak/keycloak-role-drift` de la ola 0.
- El detector falla **a propósito** cuando hay drift: su fallo es su función, y la visibilidad va por la alarma
  `K8sCronJobFailed` (topic Crons), no por ArgoCD.
- Arreglo del patrón: health global `resource.customizations.health.batch_CronJob` → `Healthy` en el `argocd-cm`
  (pocharlies-org/k8s-gitops-pocharlies#515, pendiente del sync de la app `argocd`). Nota del architect:
  `nota-architect-health-detector.md` en DGX-626; el drift que lo disparó, en SC-2005.
- ArgoCD **no reintenta solo** un sync `Failed` del mismo SHA (7bc9dff: Failed a las 08:26, detector verde a las 08:30, sin
  repetición). Tras sanar la causa se re-dispara con un commit nuevo en `main` (este cambio es el ejemplo), nunca con
  `argocd app sync` a mano.

## 8. Decisiones y trampas

- **Los MacBooks son nodos del cluster** (INFRA-1794, Dani 15-12-2026): `mac-casa`, `mac-air` y `mac-cb`, cada uno una
  VM Linux de Colima (vz) con Tailscale dentro y `k3s agent`, taint `dedicated=mac:NoSchedule`, sin GPU. El alta es
  `scripts/mac-node/join-mac.sh` (labels y taint los declara el propio agente en su `config.yaml`, no `labels-job.yaml`).
  El tamaño de la VM es el tope de lo que el cluster puede quitarle al Mac. Solo entra lo que admite la ClusterPolicy
  `mac-dedicated-only` (DaemonSets de sistema, el helper de local-path y los workspaces de Orca con
  `orca-pods/mac-workspace=true` creados por su daemon). Trampa: en Colima el disco de datos lo monta Lima, sin unidad
  systemd; `k3s-mac-mounts` (ExecStartPre del agente) falla hasta que esta montado y `Restart=always` reintenta.
- **Un Mac apagado no tiene Node** (DGX-2328, Dani 17-12-2026): su `mac-worker-agent` (DGX-2276) lo borra tras parar la
  VM con la SA de ese Mac (`mac-worker-agent-<mac>` de dgx-infra, delete solo de su Node), y el `k3s agent` lo registra
  de nuevo al encender. Así la salud de /vivo y Keep cuentan como caído solo un Mac encendido que deja de responder.
- `README`/`docs/architecture.md` aún dicen k3s v1.32.5 y «ubuntu único control-plane»: el cluster real tiene `ks5-cp-1/2/3`
  (README desfasado).
- El edge no ve namespaces fuera de su allowlist: una ruta pública «en el namespace de la app» no funciona
  (Traefik descarta la ruta entera —`failed to get service <ns>/<svc>: namespace is not within watched
  namespaces` en sus logs— y el host responde 404 con todo `Synced`). La receta es un `Service` ExternalName
  dentro de `traefik-edge`, en el mismo fichero del host, referenciado por la IngressRoute sin `namespace`
  (`edge-chat-public` en `chat-public.yaml`; `edge-horarios-alphalink` en `horarios-alphalink-public.yaml`,
  SC-2532). **No** se amplía `providers.kubernetescrd.namespaces` con la namespace del producto: cambia los
  args del DaemonSet (reinicio en cada nodo, hostPort 443) y dejaría que una namespace de producto cargue sus
  propias rutas en el edge compartido sin pasar por este repo.
- `NodeDiskFilling` (`kubernetes/node-capacity-alerts.yaml`) avisa al 80 %, salvo en los Sparks `gx10-ec3d` y
  `nvidia-dgx`, que avisan al 90 % (INFRA-2335: gx10-ec3d vive al ~88 % por diseño), y `dgx3`, excluido (SC-5400).
  `NodeDiskNearEviction` (crítica, >90 %) cubre todos los nodos.
- `prune: false` en `k8s-infra`: quitar un fichero de `kustomization.yaml` no borra el recurso en el cluster.
- El ConfigMap de runtime `control-nexus/company-control` (mandos del host, lo escribe el panel
  dgx-dashboard; no está en git) tiene su clave `desired` protegida por la ClusterPolicy
  `company-control-solo-panel` de `platform/kyverno/policies.yaml`: desde el host no se puede
  declarar una ventana de reinicio de Orca (INFRA-1736). `observed` la publica el x86 y sigue pasando.
- `docs/runbook-cloudflare-lan-record-budget.md`: límite de registros LAN en Cloudflare; leer antes de añadir hosts.
- El bloque `e-dani.com:53` de `networking/dns/coredns-custom.yaml` es **generado y commiteado** por
  `scripts/gen_coredns_edani.py` (INFRA-902): fija a `traefik-lan` todo `Host(\`*.e-dani.com\`)` servido por una
  IngressRoute de `networking/traefik-lan/`. Ya no se añaden nombres a mano. Un nombre sin fijar cae en `forward` y
  responde la MagicDNS del nodo del cliente, porque cada nodo resuelve en su réplica de `coredns-local` (INFRA-1019): los
  nodos de OVH reciben las IPs públicas del borde y los de casa pueden recibir otras, así que el cliente va por LAN o por
  el borde público según el nodo en el que corra (en Harbor el proxy de Cloudflare corta los cuerpos de más de ~100 MB:
  413/502 en un push de capa grande — SC-2443/SC-2445; el probe libreplay alternaba al borde — INFRA-889). Un nombre que
  NO deba fijarse va en `networking/dns/coredns-edani-exclusions.yaml` con `reason` de una línea (no es recurso k8s: no va
  al `kustomization.yaml`). Un nombre cuyo backend vive en los nodos del DC puede fijarse al `traefik-edge` del interior del
  clúster en vez de a la LAN: se declara en `networking/dns/coredns-edani-edge-pins.yaml` (mismas reglas: `reason` de una
  línea, no es recurso k8s) y su destino es el Service ClusterIP `traefik-edge-cluster`
  (`networking/traefik-edge/edge-cluster-service.yaml`, delante del DaemonSet hostNetwork del edge). Es la fijación de
  `harbor.e-dani.com`: fijar Harbor a `traefik-lan` mandaba cada capa de imagen OVH → casa → OVH a 0,25 MB/s (SKIRM-621;
  medido 24-11: 42 MB en 170 s por la LAN vs 4 s por el edge). El job de CI `coredns-edani-guard` (`gen_coredns_edani.py --check` +
  `tests/test_coredns_edani_contract.py`) falla si un Host no está ni fijado ni excluido, si el bloque commiteado tiene
  drift, si una exclusión o un pin edge no tiene `reason`, si una exclusión o un pin edge queda rancio, o si un nombre está
  excluido y fijado a edge a la vez. `dgx` y `s3` van fijados por `hosts` a la VIP
  `192.168.50.240` (nunca por `rewrite`, que los sombrearía), alcanzable también desde los cp (medido 15-10-2026).
  Renombrar el Service `traefik-lan` rompe todas las líneas `rewrite` a la vez. El bloque `x86-taile0ad27.server` (ts.net)
  no lo toca el generador: queda byte a byte intacto.
- ExternalSecret de 1Password (INFRA-511): un commit que solo cambie la clave o el store de un ES escrito para
  `onepassword` no marca su app OutOfSync (ArgoCD ignora esos campos, `argocd/values.yaml` de k8s-gitops-pocharlies):
  reescríbelo a la forma de Connect. Reconstrucción total: Harbor lee sus secretos por Connect y la imagen de Connect
  está en Harbor; ver `docs/disaster-recovery.md`.
- El store `onepassword` va en la última wave (30) a propósito: con el cupo agotado queda `InvalidProviderConfig` y
  bloquearía las waves siguientes; un recurso nuevo con wave > 30 lo rompe (`test_onepassword_store_wave_contract`).
- 1Password Connect (INFRA-511/520): Deployment de réplica única, emptyDir, sin PVC — SPOF aceptado (si cae, ESO
  conserva el último valor de cada Secret). Las 13 PushSecret de Hermes (ns hermes) permanecen en el store SDK
  `onepassword`: el proveedor Connect no implementa SecretExists, que exige updatePolicy IfNotExists; por eso el
  store SDK sigue vivo y gasta cupo. Credenciales de arranque fuera de banda, sin ES; rotación en la sesión semanal.
  Runbook: `docs/runbook-1password-connect.md`.
- Un ExternalSecret fuera de `litellm` con un ítem `alibaba-model-studio*` se rechaza al aplicar (mensaje DGX-619;
  POLICY 8). Usa el plan-gateway. `failurePolicy: Ignore`: si Kyverno cae, se admite. Sin medir: un ítem referido por
  UUID en vez de por título y `find.tags`/`find.path` no están cubiertos.
- Agente de casos de Postia (DGX-1218, épica DGX-1209): los clients `correo-agente-lectura` (solo los
  `agentgateway-read:<ruta>` de sus perfiles, ningún `agentgateway-write*`) y `correo-ejecutor`
  (`agentgateway-write:correo-ejecutor` y `agentgateway-read:shopify-admin`) los reconcilia un único script con la tabla
  de roles fija por `CLIENT_ID` (`correo-agente-clients.yaml`, ola 24); el rol lo crea `agentgateway-domain-roles` (ola
  19). Mismo molde que `hermes-enviar` (retirado en SC-7662): el secreto se siembra en 1Password tras el sync (RUNBOOK 19).
- Envío de correo de Hermes (INFRA-676, épica INFRA-480; RETIRADO en SC-7662 el
  10-12-2026 con los perfiles de Hermes secretaria y el plugin `enviar`: clients y
  secretos revocados por security; `workspace-envio` y `:workspace-borrador` quedan
  como roles inertes): el client `hermes-enviar` (service account, roles
  exactamente `agentgateway-read:workspace` y `agentgateway-write:workspace-envio`, `fullScopeAllowed=false`) y los
  roles `agentgateway-write:workspace-envio` y `:workspace-borrador` los crea `platform/keycloak-next` por hooks
  PostSync (`hermes-enviar-client.yaml` en la ola 24, `agentgateway-domain-roles` en la 19), nunca a mano. El hook no
  gestiona el secreto: se siembra en 1Password `hermes-kc-enviar` tras el primer sync (RUNBOOK 18) y tiene que estar
  antes del chart de Hermes. `workspace-borrador` tiene un único titular revisado, `secretaria-skirmshop` (solo redacta borradores; nunca
  envía). El hook solo lo tolera; la concesión en el realm la hace el proceso de identidades de secretaria (INFRA-494).
  Entre el merge y la concesión `keycloak-role-drift` da `DRIFT:` (el catálogo declara un titular que el realm aún no
  tiene). En el primer sync,
  `keycloak-role-drift` puede dar `DRIFT:` hasta que acaban los hooks; se limpia solo.
- Navegador de las secretarias (SC-2238): `agentgateway-write:browser-navegacion` (27 tools de `/browser`, regla en
  k8s-agentgateway-pocharlies#191) y sus cuatro titulares (los cuatro retirados en SC-7662; el rol queda inerte) (`service-account-hermes-secretaria`, `-dani`, `-leila` y `-casa`; el de `-skirmshop` quedó fuera por
  veredicto de Security, DGX-760 comentario 30717: lectura de negocio, INFRA-492) están declarados en
  `ROLES.yaml`, `PRINCIPALS.md` y `ROUTE-ROLES.md`; `tests/test_keycloak_rbac_browser_navegacion_contract.py` fija que
  las dos copias de la lista son el mismo conjunto de 27 (corte de Security, sin las 13 sensibles). El rol NO está en `ROLE_NAMES` del hook `agentgateway-domain-roles`: se
  crea y se concede en el realm a mano (API admin, sin composites ni el rol pelado, admin events enlazados al ticket), y
  hasta entonces `keycloak-role-drift` da `DRIFT:` (rol catalogado que el realm aún no tiene). Orden: este catálogo se
  fusiona ANTES de crear/conceder el rol, y la concesión sigue de inmediato para cerrar la ventana.
- longhorn-single (1 réplica, Delete, sin dataLocality) existe solo a mano en el clúster, no está en git y no se usa: no
  garantiza en qué nodo cae la réplica. Para un volumen local de un nodo, longhorn-strict-local.
- `coredns-local` y `dgx-edge-proof` comparten la ola final (30) con el store `onepassword`. No añadir olas posteriores ni hooks PostSync a `k8s-infra`: volverían a hacer que el sync espere la salud de los DaemonSets.
- `dgx.e-dani.com`, prioridad 455 (DGX-2434): estáticos sin datos de la consola y del chasis, `GET`/`HEAD` sin SSO
  solo con user agent `DGXSesion/1`. `/api` y `/oauth2` no entran. Contrato:
  `tests/test_dgx_messages_mac_estaticos_contract.py`.

- `buildkit/` lo aplica la Application `buildkit` (k8s-gitops), no `k8s-infra` (INFRA-2308): las réplicas de
  `buildkitd-arm64` y `buildkitd-arm64-dgx3` las mueve el árbitro y Argo las ignora. El Service `buildkitd-arm64`
  selecciona `builder-pool: arm64`, que llevan los dos pods.
- `buildkitd-amd64` (INFRA-2123): la caché es tmpfs en sauvage y el GC no borra capas en uso; una sola base de 36 GB
  dejó sin caché a las demás. No entran bases de más de 8 GB comprimidas (regla en `docs/images/bases.md`, sin
  control automático).

- Poda de OpenClaw/Hermes (Orca 4749, 30-12-2026): fuera `networking/traefik-lan/openclaw-lan.yaml` (IngressRoute +
  Middleware al namespace `openclaw-qwen36`, ya inexistente), `kubernetes/storage/longhorn-openclaw-encrypted.yaml`
  (ningún PVC/PV usaba la StorageClass), las rutas LAN `openclaw-k8s*` de `canonical-hosts-lan.yaml` con sus rewrites en
  `coredns-custom.yaml` y `edani-dns-divergence-watch.yaml`, y la etiqueta `workload.openclaw=true` del
  `kubernetes/node-labels/labels-job.yaml`. Los permisos `rbac-hermes-despliegue` ya habían salido en #773 (DGX-2519).
  Quedan a propósito: en `openclaw.e-dani.com` los callbacks de proveedores (`gmail-pubsub*`, `/telegram-webhook` →
  `sauvage-localhost`) y el namespace `hermes`, que no declara git y dentro tiene el PVC `hermes-data` (30Gi Retain con
  `argocd.argoproj.io/sync-options: Delete=false,Prune=false`) y dos PV `Released`; borrarlo sería destruir datos no
  declarados. El deploy de `k8s-infra` tiene `prune: false`: lo podado queda huérfano en el clúster hasta un sync con
  `--prune`.

Última verificación contra el código: 2026-10-08 · e5fe657 (origin/main)
