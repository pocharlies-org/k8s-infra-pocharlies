# INFRA-1894 evidence (branch INFRA-1894-admision-orca, 2026-12-22)

## Cambios del dictamen del architect

- Fuente única: la policy lee el ConfigMap no secreto `orca-atlantic-pods-admission`
  (`<release>-admission` del chart de orca-pods) con `resource.Get`; las listas de cuentas Jira,
  Secrets de instancia, Secrets fijos por proyecto, Secrets auxiliares, prefijos de git y
  `repo-owner` salen de él. Si falta o le faltan claves, la primera validación deniega.
  Las copias de la lista en `tests/test_orca_pods_admission_policy_contract.py` se quitaron.
- Contrato del ConfigMap (claves `data`, todas de texto):
  `jira-accounts`, `jira-secrets` (`cuenta=secret`), `workspace-secrets`, `project-secrets`
  (`repo=secret`), `aux-secrets`, `git-secret-prefix`, `git-write-secret-prefix`, `repo-owner`.
  El chart mantiene fuera `orca-atlantic-pods-github-app-key`, `-github-write-app-key` y
  cualquier otro `orca-atlantic-pods-*`; su test de chart debe comprobarlo.
- `webhookConfiguration.timeoutSeconds: 5` en las cuatro ValidatingPolicy (aceptado por el
  CRD de Kyverno 1.18.1 en el dry-run del servidor).
- `tests/kyverno/orca-pods/run-live.sh`: prueba versionada, no ejecutada aquí, de exec/patch/delete
  con `--as` sobre cada una de las dos SAs (permitido en un pod de sesión propio, denegado en
  otro pod del namespace); crea y borra solo sus pods y nunca toca
  `orca-atlantic-pods-daemon-0`.
- Fixture `allow-recipe-workspace-atlantic-local-disk`: pod de sesión en `atlantic` con disco
  local de INFRA-1871 (`nodeSelector` hostname atlantic, `priorityClassName: resident`,
  initContainer `restaurar`, sin label/toleración de Mac).
- Cabecera de la policy: hoy deniega el pod del proyecto `k8s`; su ampliación es INFRA-1892.
- **PR del chart de orca-pods**: no creada en esta sesión porque el hook de aislamiento de
  worktree rechaza comandos git en `/home/dibanez/k8s/orca-pods` (rama pedida
  `INFRA-1894-lista-admision`, worktree propio en `/home/dibanez/k8s/orca-pods/.claude/worktrees/`).
  La policy y los fixtures esperan el ConfigMap; #736 no debe fusionarse antes del PR del chart.

## Criterios de 00-spec.md

- C2: PASS offline: pod de la receta con la SA de paseo, pod con la SA del daemon, pod en
  `atlantic` con disco local, y auxiliares `-subir`/`-borrar` (pass 1, fail 0, error 0).
- C3: PASS offline CREATE: rechaza SA incorrecta, label ausente, Secret fuera de lista, git de
  otro proyecto, Jira de otra cuenta, `orca-atlantic-pods-*` no permitido, restricted incumplido,
  hostPath, automount; sin ConfigMap de admisión deniega con fail 1. UPDATE/DELETE/exec quedan
  cubiertos por contrato y por `run-live.sh` (pendiente de ejecutar tras fusionar).
- C4: PASS: las dos SAs en cada fixture y contrato en verde.

## 1. Server dry-run de la policy (nada se aplica) -- PASS
Command: `kubectl apply --dry-run=server -f platform/kyverno/orca-pods-admission.yaml`
```
validatingpolicy.policies.kyverno.io/orca-pods-workspace-create created (server dry run)
validatingpolicy.policies.kyverno.io/orca-pods-workspace-update created (server dry run)
validatingpolicy.policies.kyverno.io/orca-pods-workspace-delete created (server dry run)
validatingpolicy.policies.kyverno.io/orca-pods-workspace-exec created (server dry run)
```

## 2. Offline, Kyverno CLI v1.18.1 (la del cluster): `tests/kyverno/orca-pods/run-offline.sh` -- PASS
Comando: `tests/kyverno/orca-pods/run-offline.sh` (en el worktree, sin clúster).
`tests/kyverno/orca-pods/values.yaml` da las etiquetas de namespace y `context.yaml` mockea el
ConfigMap `orca-atlantic-pods-admission` para `resource.Get`. El runner exige pass: 1, fail: 0
en allow-* y fail: 1, error: 0 en deny-*, así que un skip cuenta como fallo.
```
PASS  deny-aux-projected  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-aux-wrong-name  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-jira-wrong-account  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-automount-token  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-hostpath  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-missing-label  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-other-sa  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-privileged  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-projected-audience  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-pod-run-as-root  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-secret-env-not-allowed  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-secret-orca-atlantic-pods-wildcard  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-secret-other-project  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  deny-secret-outside-project-list  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 )
PASS  allow-aux-borrar  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-aux-subir  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-recipe-workspace-atlantic-local-disk  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-recipe-workspace-daemon-sa  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-recipe-workspace-paseo-sa  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
failures: 0
```
Sin `context.yaml` (ConfigMap ausente), el mismo CLI da `pass: 0, fail: 1, error: 0` con el
mensaje «falta el ConfigMap orca-atlantic-pods-admission ... sin esa fuente no se admiten pods».

## 3. kustomize build . -- PASS
```
rc=0
```

## 4. Render real de la receta con values de producción -- PASS
Se comprobaron de nuevo los manifiestos de `/tmp/orca-render` (pod_manifest y
estado_pod_manifest con `k8s-orca-pocharlies/values/orca-atlantic-pods.yaml`, proyectos con
Secrets propios/fijos/de instancia, Jira, `subir`, `borrar`) contra la policy nueva con
`kyverno apply ... --context-file tests/kyverno/orca-pods/context.yaml`: los 6 casos dan
`pass: 1, fail: 0, error: 0`.

## 5. `pods/log`
No es cubrible por admisión: `kubectl logs` es GET y el apiserver no llama a webhooks en
lecturas. Queda en el Role RBAC `orca-atlantic-pods-workspace-creator`.

## 6. Pendiente en vivo (no ejecutado aquí)
- `tests/kyverno/orca-pods/run-live.sh` tras fusionar el chart y la policy: exec, patch y delete
  con `--as` para las dos SAs sobre pods propios.
- Confirmar que Kyverno 1.18.1 evalúa CONNECT `pods/exec` con `resource.Get` y los mensajes.
- Abrir, suspender, reanudar y cerrar sesión con la policy puesta.
- INFRA-1892 (pod del proyecto `k8s`): sigue denegado; se amplía en esa historia.
