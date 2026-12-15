#!/bin/sh
set -eu

umask 077

# INFRA-1736 C4 (decisión pm 13-12): el mando del panel se prueba SIN el SSO de
# Dani con un principal declarado por PR en este reconciliador. Owns EXACTLY ONE
# IdP fact — el usuario humano de pruebas qa-con-rol@e-dani.com del realm
# "edani": existe, está habilitado, lleva la contraseña de su ítem 1Password
# (vault k8s-pocharlies, ítem keycloak-next-qa-con-rol, aplicada vía el
# ExternalSecret qa-con-rol-fixture-user-credentials) y es miembro del grupo
# /company-operator — el único grupo que las escrituras de company-control
# admiten (routes_company_control.py, GRUPO_OPERADOR: sin él, 403
# not_company_operator). Con este fixture la comprobación es repetible sin
# tocar el SSO del dueño.
#
# Segundo hermano de la familia qa-admin-fixture-user.sh (SC-7504): la
# maquinaria (resolución por username exacto, alta, nombres de perfil,
# re-aplicación de contraseña, flujos ensure/audit/rollback) viene de
# fixture-user-common.sh (OWU-28-g, SKIRM-494) y la mitad de membresía de grupo
# de group-fixture-user-common.sh, compartidas verbatim — nunca forked. Sin
# realm role más allá de default-roles-edani (Keycloak lo cria con el usuario) y
# sin otra escritura de grupo que esta única membresía.
#
# El grupo NO se crea aquí: /company-operator es un hecho del realm que ya
# existe — lo exige el backend del panel (routes_company_control.py) y el hook
# agent-jake-user.sh (INFRA-1741) lo nombra como FORBIDDEN_GROUP; ningún
# manifiesto de este repo lo cria. Que falte aquí significa que el realm se
# movió bajo el fixture: fail loud, nunca criar un grupo de escritura desde un
# PostSync.
#
# La contraseña nunca aparece en argv, stdout ni ningún fichero que este hook
# escriba: llega a kcadm solo por el entorno KC_CLI_PASSWORD de la única
# invocación set-password (kcadm 26 lo lee como default de --new-password). Una
# FIXTURE_PASSWORD vacía falla antes de cualquier mutación. El ítem es de
# security, creado antes del merge (precedente keycloak-next-qa-admin,
# SC-7504).
#
# Corre DENTRO de la imagen de Keycloak pinned, que no trae awk (SC-1215). Solo
# se invocan kcadm más sed/grep/tr/wc/rm/sleep/head; el contract test lo
# audita. El veredicto es una línea JSON sanitizada.

MODE="${MODE:-ensure}"
KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak.keycloak.svc.cluster.local}"
REALM="${REALM:-edani}"
USERNAME="${USERNAME:-qa-con-rol@e-dani.com}"
USER_GROUP="${USER_GROUP:-/company-operator}"
# La identidad de este reconciliador es fija; no se le puede apuntar a otro
# realm, grupo o usuario por entorno. La guarda compara contra estas literales,
# nunca contra una variable que el entorno pudiera mover.
REALM_PIN="edani"
USERNAME_PIN="qa-con-rol@e-dani.com"
USER_GROUP_PIN="/company-operator"
# Quién es dueño del grupo al que este fixture entra: nombrado en el fallo.
GROUP_OWNER="the realm itself (the panel company-control guard requires it)"
# Los nombres de perfil del fixture: fijos, no secretos, no conmutables por
# entorno. Solo tienen que ser no vacíos para que el login pase.
PROFILE_FIRST_NAME="QA"
PROFILE_LAST_NAME="Company Operator Fixture"
KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"
ADMIN_CONFIG=/tmp/kcadm-qa-con-rol-fixture-admin.config
KCADM_OUT=/tmp/kcadm-qa-con-rol-fixture-reply.txt

KCADM_TMP_FILES="${KCADM_OUT}"
. "${0%/*}/kc-admin-common.sh"
. "${0%/*}/fixture-user-common.sh"
. "${0%/*}/group-fixture-user-common.sh"

group_fixture_main
