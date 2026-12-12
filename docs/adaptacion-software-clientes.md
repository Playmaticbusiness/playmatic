# Adaptación del software de clientes (backend multi-tenant + panel)

Fecha: 12 de diciembre de 2026. Revisión del código subido en el commit `b3622cb`
(149 archivos) frente a lo que hoy funciona en producción de prueba: el servidor
TypeScript de `src/` desplegado en Render
(`playmatic-webhook-5aiq.onrender.com`), que recibe DMs de Instagram y responde
con eco. Decisión de Emilio: el producto es el software del portátil; el
servidor de Render fue la prueba de conexión con Meta y se retira cuando el
backend reciba los eventos.

## ⚠️ Urgente: secretos reales en el repositorio público

En `backend/app/core/config.py` hay valores por defecto que no parecen
placeholders: la contraseña de PostgreSQL, la de Redis y el **app secret de
Instagram** (32 caracteres, formato real). El repo es público: hay que
**rotar esos secretos** (regenerar el app secret en Meta y cambiar las
contraseñas) y dejar los defaults vacíos, cargando todo por entorno. El token
de página y la clave de Gemini están vacíos por defecto, correcto.

## Inventario

### Backend (`backend/`, FastAPI + Python 3.12)

- API v1 con endpoints de autenticación, dashboard (clientes, conversaciones,
  reservas, mesas, ajustes, analíticas), realtime, health y webhooks.
- Modelos: tenant, usuario, credenciales de canal, conversación, conocimiento
  (RAG con pgvector), reservas. Migraciones Alembic 0001–0004.
- Servicios: agente LLM con Google GenAI (Gemini, con modelos de reserva y
  embeddings), cliente de Meta, reservas, notificaciones, RAG, webhook.
- Workers asíncronos con ARQ sobre Redis; deduplicación de webhooks en Redis
  (TTL 24 h) y rate limiting.
- Infraestructura presupuesta: PostgreSQL (con pgvector) y Redis.
- Tests: 5 archivos en `backend/tests/`.

### Frontend (`frontend/`, Next.js)

- Panel con login, admin (clientes), dashboard (analíticas, conversaciones,
  menú, reservas, ajustes, mesas) y callback OAuth de Meta
  (`/oauth/meta/callback`), lo que sugiere onboarding de clientes por OAuth.

### Despliegue (`deploy/`, `docker-compose.prod.yml`)

- Pensado para un VPS (Hetzner) con Docker Compose: Caddy con TLS automático
  para `playmatic.es`, `app.playmatic.es` y `api.playmatic.es`, frontend,
  API, worker, PostgreSQL y Redis. Es la arquitectura del antiguo callback
  `api.playmatic.es/api/v1/webhooks/meta`, hoy sin responder porque ese VPS
  no está activo.

## Webhook de Meta: backend frente a Render

- Backend: `GET/POST /api/v1/webhooks/meta`
  (`backend/app/api/v1/endpoints/webhooks.py`). Verificación con token maestro
  o por tenant; firma HMAC validada en el servicio; eventos normalizados,
  deduplicados y encolados en ARQ para procesado asíncrono; enrutado por
  credenciales de canal del tenant. Es, sobre el papel, muy superior al
  servidor de Render.
- Render (TypeScript): verificación y firma correctas tras el endurecimiento
  del 12 de diciembre, un único token global, respuesta eco inmediata, sin
  base de datos ni colas. Probado de extremo a extremo con un DM real.

## Qué falta para que el backend reciba los eventos reales

1. **Alojamiento activo**: el stack necesita VPS (o equivalente) con Docker,
   PostgreSQL+pgvector, Redis, API, worker y frontend. Render gratis no
   cubre ese conjunto de forma razonable; el diseño original (VPS Hetzner,
   unos pocos euros al mes) sigue siendo el camino.
2. **DNS**: `api.playmatic.es` y `app.playmatic.es` apuntando al servidor
   para que Caddy emita los certificados.
3. **Variables de entorno reales** en el servidor (`.env.prod`): secretos de
   Meta rotados, token de página, clave de Gemini, contraseñas nuevas.
4. **Cambio de callback en Meta**: de la URL de Render a
   `https://api.playmatic.es/api/v1/webhooks/meta`, con el token de
   verificación que configure el backend. El campo `messages` ya está
   suscrito en el producto Instagram.
5. **Primer tenant**: dar de alta la cuenta de Playmatic como tenant con sus
   credenciales de canal para probar el flujo completo (DM → agente →
   respuesta) antes de clientes.
6. **Trámite Meta**: App Review con acceso avanzado a
   `instagram_manage_messages` y verificación del negocio para atender
   cuentas de clientes; callback de borrado de datos.

## Plan priorizado

1. Rotar secretos expuestos y limpiar defaults en `config.py`. [código + trámite]
2. Levantar el stack en un VPS con Docker Compose y DNS. [despliegue]
3. Alta del tenant Playmatic y prueba de extremo a extremo cambiando el
   callback de Meta al backend; retirar el servicio de Render. [código + despliegue]
4. Revisar onboarding OAuth de clientes y panel con un cliente piloto. [código]
5. App Review y verificación del negocio en paralelo. [trámite]
