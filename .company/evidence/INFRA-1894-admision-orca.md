# INFRA-1894 evidence (branch INFRA-1894-admision-orca, 2026-12-22)

## 1. Server dry-run de la policy (nada se aplica) -- PASS
Command: kubectl apply --dry-run=server -f platform/kyverno/orca-pods-admission.yaml
```
validatingpolicy.policies.kyverno.io/orca-pods-workspace-create created (server dry run)
validatingpolicy.policies.kyverno.io/orca-pods-workspace-update created (server dry run)
validatingpolicy.policies.kyverno.io/orca-pods-workspace-delete created (server dry run)
validatingpolicy.policies.kyverno.io/orca-pods-workspace-exec created (server dry run)
```

## 2. Offline, Kyverno CLI v1.18.1 (la del cluster): tests/kyverno/orca-pods/run-offline.sh -- PASS
Las cuatro ValidatingPolicy acotan el namespace en matchConstraints.namespaceSelector
(kubernetes.io/metadata.name In [orca]); tests/kyverno/orca-pods/values.yaml da las etiquetas
del namespace al CLI para que evalúe los 16 casos (sin ellas los saltaría). El runner exige
pass: 1, fail: 0 en allow-* y fail: 1, error: 0 en deny-*, así que un skip cuenta como fallo.
```
PASS  deny-aux-wrong-name  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: los pods auxiliares de la receta (orca-pods/copia-de) solo pueden ser <nombre>-subir o <nombre>-borrar.]
PASS  deny-jira-wrong-account  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un Secret montado como volumen no está en la lista permitida del proyecto (o es un orca-atlantic-pods-* fuera de la lista ]
PASS  deny-pod-automount-token  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: la receta no automonta el token de la ServiceAccount (automountServiceAccountToken: false).]
PASS  deny-pod-hostpath  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: la receta solo monta volúmenes persistentVolumeClaim, configMap y secret (nada de hostPath, emptyDir, CSI ni projected).]
PASS  deny-pod-missing-label  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un pod creado por los daemons de Orca en orca debe llevar la etiqueta app.kubernetes.io/name=orca-pods-workspace.]
PASS  deny-pod-other-sa  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un pod creado por los daemons de Orca en orca debe usar la ServiceAccount orca-atlantic-pods-workspace.]
PASS  deny-pod-privileged  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: Pod Security restricted: cada contenedor desactiva allowPrivilegeEscalation, no es privileged, tira todas las capabilities ]
PASS  deny-pod-run-as-root  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: Pod Security restricted: el pod lleva runAsNonRoot: true y seccompProfile RuntimeDefault (o Localhost).]
PASS  deny-secret-env-not-allowed  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un Secret referido por secretKeyRef o secretRef no está en la lista permitida del proyecto (o es un orca-atlantic-pods-* f]
PASS  deny-secret-orca-atlantic-pods-wildcard  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un Secret montado como volumen no está en la lista permitida del proyecto (o es un orca-atlantic-pods-* fuera de la lista ]
PASS  deny-secret-other-project  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un Secret montado como volumen no está en la lista permitida del proyecto (o es un orca-atlantic-pods-* fuera de la lista ]
PASS  deny-secret-outside-project-list  (pass: 0, fail: 1, warn: 0, error: 0, skip: 0 ) [1 -  INFRA-1894: un Secret montado como volumen no está en la lista permitida del proyecto (o es un orca-atlantic-pods-* fuera de la lista ]
PASS  allow-aux-borrar  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-aux-subir  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-recipe-workspace-daemon-sa  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
PASS  allow-recipe-workspace-paseo-sa  (pass: 1, fail: 0, warn: 0, error: 0, skip: 0 )
failures: 0
```

## 3. kustomize build . -- PASS
```
rc=0
```

Nota: el CLI 1.18.1 offline solo simula CREATE sobre Pods; las reglas UPDATE (patch), DELETE y
CONNECT (pods/exec) están fijadas por tests/test_orca_pods_admission_policy_contract.py y se
prueban en vivo (kubectl --dry-run=server --as=...) cuando la policy esté sincronizada.
`pods/log` no es cubrible por admisión (kubectl logs es GET; el apiserver no llama a webhooks
en lecturas) y queda en el Role RBAC orca-atlantic-pods-workspace-creator.

## 4. Render real de la receta con values de producción -- PASS
Se renderizaron con chart/orca-pods/files/recipes/k8s-lib.sh (pod_manifest y
estado_pod_manifest) y k8s-orca-pocharlies/values/orca-atlantic-pods.yaml:
- pod de proyecto con Secrets propios y rol Jira (dgx-messages, maker), con init restaurar de S3
- pod de proyecto con turno y litellm fijo (skirmshop-mails, security)
- pod con Secrets de instancia (OpenMontage sin Secrets declarados y sinRepo)
- pods auxiliares -subir y -borrar
Todos pasan `kyverno apply platform/kyverno/orca-pods-admission.yaml` con fail: 0.
La lista exacta de Secrets `orca-atlantic-pods-*` que la receta monta de verdad y que choca
con la condición literal «nunca orca-atlantic-pods-*» es:
orca-atlantic-pods-git, orca-atlantic-pods-agentgateway, orca-atlantic-pods-hindsight,
orca-atlantic-pods-jira-maker, -cto, -tech-lead, -architect, -qa, -it, -security, -pm,
-secretaria, -supervisor (13 nombres; se admiten por nombre exacto y acotados a la cuenta Jira
del pod; cualquier otro orca-atlantic-pods-*, también -github-app-key y -github-write-app-key,
se deniega). Decisión de security en la PR.

## 5. Pendiente en vivo (no ejecutado aquí: límite de la tarea; lo prueba qa)
- C1 antes de la policy (comportamiento actual sin policy) en namespace de prueba.
- C2 abrir, suspender, reanudar y cerrar sesión con la policy puesta.
- C3 rechazos de CREATE, exec, patch y delete con las dos ServiceAccounts; falta comprobar en
  vivo que Kyverno 1.18.1 casa `pods/exec` CONNECT y que los mensajes salen.
- C4 las dos ServiceAccounts (system:serviceaccount:paseo:orca-atlantic y
  system:serviceaccount:orca:orca-atlantic-pods-daemon) en sus rechazos.
