# Auditoría de la conexión con Meta (Instagram Messaging)

Fecha: 12 de diciembre de 2026. Alcance: `src/` (servidor webhook), `.env.example`, `package.json`, `netlify.toml`.
Nota: esta auditoría la hizo Muse directamente tras dos intentos fallidos/lentos del agente de Antigravity.

## 1. Qué está hecho y funciona

- **Verificación del webhook** (`src/server.ts`, GET `/webhook`): responde `hub.challenge` en texto plano si `hub.mode=subscribe` y el token coincide. Correcto según Meta.
- **Recepción de eventos** (POST `/webhook`): responde `200 EVENT_RECEIVED` de inmediato y procesa en segundo plano, evitando reintentos por timeout de Meta.
- **Captura de `rawBody`** para validar la firma HMAC sobre el cuerpo exacto, y comparación con `crypto.timingSafeEqual` en `src/middleware/signature.middleware.ts`.
- **Procesado de DMs** (`src/services/instagram.service.ts`): ignora ecos (`is_echo`), extrae remitente/texto/`mid`, y también entiende el formato del simulador de pruebas del panel de Meta (`entry.changes`).
- **Envío de respuesta** vía Graph API `v20.0/me/messages` con token Bearer.
- Extras correctos: endpoint `/health`, apagado elegante (SIGINT/SIGTERM), tipos TypeScript de los payloads.

En resumen: el esqueleto técnico del webhook está bien planteado y sirve como base.

## 2. Problemas y riesgos (por gravedad)

1. **La firma no protege nada (crítico).** El middleware es *fail-open*: sin cabecera de firma deja pasar, con formato raro deja pasar, si la firma no coincide deja pasar, y si hay excepción deja pasar. Cualquiera puede enviar eventos falsos al webhook. En producción debe ser *fail-closed* (403), con el modo permisivo solo tras una variable de entorno de desarrollo.
2. **Secreto por defecto en el código y en logs (alto).** `src/config.ts` trae un `META_VERIFY_TOKEN` por defecto escrito en el repo, y `src/server.ts` imprime el verify token al arrancar y en cada verificación. Hay que quitar el valor por defecto, rotar ese token y no registrar secretos.
3. **Un solo token global: no hay multi-empresa (alto para el producto).** Todo cuelga de un único `META_PAGE_ACCESS_TOKEN` en `.env`. Para software para empresas falta: onboarding OAuth de cada negocio, intercambio a tokens de larga duración, almacenamiento por cliente (base de datos) y enrutado del evento a la empresa dueña de la cuenta que recibe el DM.
4. **La respuesta es un eco, no el chatbot (alto funcional).** `sendInstagramMessage` responde «He recibido tu mensaje…». No está conectado con PlayBot (el prompt y Groq viven en `api/chat.js`, separados), ni hay historial de conversación por usuario.
5. **Sin idempotencia ni cola (medio).** Meta reintenta webhooks; sin deduplicar por `mid` habrá respuestas duplicadas. El procesado es en memoria: si el servidor se reinicia, los eventos en curso se pierden.
6. **Cobertura parcial de eventos (medio).** Solo texto en `entry.messaging`. Faltan adjuntos, quick replies, postbacks, menciones en stories, reacciones y acuses de lectura/entrega.
7. **Ventana de mensajería de 24 h sin controlar (medio).** No se registra cuándo escribió cada usuario ni se evita responder fuera de ventana (Meta lo rechaza y puede penalizar la app).
8. **Versión de Graph API antigua y errores sin gestión (medio-bajo).** `v20.0` es de 2024; conviene subir a la vigente. Los errores de envío solo se registran: sin reintentos, sin detección de token caducado/inválido.
9. **Privacidad y operación (bajo).** Se registra el payload completo, incluido el contenido de los DMs. Sin tests, sin rate limiting y sin monitorización.

## 3. Qué falta para conectar de verdad con Meta Business

**Trámites en Meta (los hace Emilio):**
- App en Meta for Developers con el producto de Instagram/Messenger configurado: URL de callback del webhook (HTTPS pública) + verify token, y suscripción a los campos necesarios (p. ej. `messages`).
- Suscribir la página/cuenta de Instagram a la app (`subscribed_apps`).
- Permisos de mensajería (p. ej. `instagram_manage_messages` / `pages_messaging`, según el flujo) con **App Review** y acceso avanzado para poder atender cuentas de otras empresas; probablemente también **verificación del negocio**.
- URLs públicas de política de privacidad (ya existe en la web) y de **eliminación de datos** (callback de data deletion), que Meta exige.
- Cuenta de Instagram profesional vinculada a una página de Facebook por cada negocio cliente.

**Código e infraestructura:**
- Endurecer la firma (punto 2.1) y quitar secretos por defecto/logs (2.2).
- Despliegue del servidor persistente con dominio HTTPS (Netlify solo sirve la web y `api/chat`; el webhook necesita host Node propio: Render, Railway, Fly.io, VPS…). Configuración por variables de entorno del host.
- Base de datos para empresas, tokens por cliente, conversaciones y deduplicación de `mid`.
- Flujo de conexión de negocios (OAuth) y renovación/gestión de tokens de larga duración.
- Conectar el motor de respuestas de PlayBot con historial por conversación y configuración por empresa.
- Actualizar la versión de Graph API y gestionar errores de token.

*Por confirmar:* si la app de Meta ya existe y en qué estado están sus permisos/revisión; si el token actual es de larga duración; dónde se pensaba desplegar el servidor.

## 4. Plan priorizado

1. **[Código] Endurecer seguridad:** firma fail-closed con flag de desarrollo, quitar token por defecto, dejar de registrar secretos y payloads completos.
2. **[Código] Despliegue mínimo:** host con HTTPS para el webhook + variables de entorno; verificar el webhook contra Meta con la cuenta propia.
3. **[Trámite] App de Meta:** configurar webhook y campos, suscribir la cuenta propia y probar DMs reales en modo desarrollo.
4. **[Código] Respuesta real:** conectar PlayBot (Groq) con historial por usuario y deduplicación por `mid`; control de ventana de 24 h.
5. **[Código] Multi-empresa:** base de datos, onboarding OAuth por negocio y tokens por cliente.
6. **[Trámite] App Review + verificación del negocio** para atender a empresas clientes en producción.
7. **[Código] Robustez:** actualizar Graph API, reintentos, monitorización y tests del webhook.
