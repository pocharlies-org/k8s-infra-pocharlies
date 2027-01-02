# INFRA-2529: /social en messages.e-dani.com

Antes: `https://messages.e-dani.com/social`, `/static/social/` y `/api/social/` contestaban 404.
Ahora: las sirve dgx-messages con sesión (401 sin ella, sin excepción para `DGXSesion/1`). Cada sesión admitida por oauth2-proxy puede vincular sus propias cuentas, como ya pasa en dgx.e-dani.com (DGX-2622).
Quien tiene que moverse: la mesa messages, con el origen `https://messages.e-dani.com` en `SOCIAL_ALLOWED_ORIGIN` (k8s-dgx-messages-pocharlies); sin él los POST de vinculación contestan 403 desde este nombre.
