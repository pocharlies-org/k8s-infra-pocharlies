# INFRA-2530: vuelta del cierre de sesión de Messages+

Antes: el cliente `dgx-messages` solo admitía volver a `https://messages.lan.e-dani.com/` y `https://messages.e-dani.com/` contestaba 404.
Ahora: admite además `https://dgx.e-dani.com/` y `https://messages.e-dani.com/`; esta última redirige (GET/HEAD) al inicio de sesión y a `/messages?embed=app`.
Quien tiene que moverse: la mesa messages, al fusionar la PR 9 de dgx-messages.
