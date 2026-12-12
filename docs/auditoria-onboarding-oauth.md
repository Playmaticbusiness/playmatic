# Auditoría del onboarding OAuth de clientes

Fecha: 13 de diciembre de 2026. Revisión directa de Muse sobre
`frontend/src/app/oauth/meta/callback/page.tsx`,
`backend/app/api/v1/endpoints/dashboard_clients.py`,
`backend/app/domain/models/channel_credential.py` y
`backend/app/services/meta_client.py`. El agente asignado se cortó por red sin
escribir el informe.

## Flujo de alta

- El admin genera un enlace OAuth de un clic por restaurante
  (`GET /dashboard/clients/meta/oauth-url` en `dashboard_clients.py`), con
  `state` firmado como JWT con propósito `meta_oauth_link` y el `tenant_id`.
- Por defecto usa **inicio de sesión de Instagram** (sin Facebook), con
  permisos `instagram_business_basic` e
  `instagram_business_manage_messages`; como alternativa, diálogo OAuth de
  Facebook con `pages_messaging`, `instagram_manage_messages` y afines.
- El callback del frontend (`/oauth/meta/callback`) devuelve el código al
  backend (`POST /dashboard/clients/meta/oauth-exchange`), que valida el
  `state`, intercambia el código en `api.instagram.com/oauth/access_token` y
  lo eleva a token de larga duración (60 días) en `graph.instagram.com`.
- La cuenta queda vinculada como credencial de canal del tenant
  (`channel_credentials`: tipo de canal, ID externo, token, app secret y
  verify token opcionales por tenant) y se suscribe al webhook con
  `subscribed_apps`. Los mensajes se enrutan al tenant por el ID de cuenta
  externa de la credencial.
- Existe además un **Token Maestro** de Playmatic como respaldo y un
  autodetectado de cuentas vía `debug_token` y `granular_scopes`, útil para
  vincular cuentas ya autorizadas en el Business Manager sin repetir OAuth.

## Huecos y riesgos

1. **Tokens en claro en base de datos**: no se encontró cifrado en reposo para
   `access_token`/`app_secret` de `channel_credentials`. Antes de clientes
   reales conviene cifrarlos (p. ej. Fernet con clave en entorno) y limitar el
   acceso a la base de datos.
2. **Renovación de tokens**: el token de Instagram dura 60 días; hay
   renovación masiva desde el panel según la auditoría del frontend, pero
   conviene verificar renovación automática programada y avisos antes de que
   caduque, o un cliente dejará de recibir respuestas sin enterarse.
3. **Trámite Meta**: para que negocios ajenos autoricen la app hace falta App
   Review con acceso avanzado a los permisos de mensajería y verificación del
   negocio; sin eso solo funcionan cuentas con rol en la app.
4. **Alta asistida, no autoservicio completo**: el enlace OAuth lo genera el
   admin desde el panel; no hay registro público de restaurantes. Para un
   piloto es suficiente y hasta preferible.
5. El Token Maestro como respaldo simplifica el arranque, pero mezcla
   credenciales entre clientes; a medio plazo cada tenant debería operar solo
   con su token.

## Conclusión

El onboarding está mucho más avanzado de lo habitual en esta fase: OAuth de un
clic con Instagram, state firmado, token de larga duración, suscripción al
webhook y autodetectado de cuentas. Los bloqueos reales para clientes son el
despliegue, el cifrado de tokens, la renovación automática y la App Review,
no el flujo de alta en sí.
