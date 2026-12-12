# Playmatic — Contexto del Proyecto

## Qué es Playmatic

**Playmatic** (`playmatic.es`, `contacto@playmatic.es`) es una agencia de automatización de redes sociales y chatbots con IA para negocios locales en Málaga y la Costa del Sol. El repositorio agrupa su web corporativa estática, una función serverless para el chatbot web (**PlayBot**), un servidor de webhook para **Instagram Messaging (Meta)** y scripts de analíticas y utilidades.

---

## Estructura del Repositorio

### 1. Web estática (raíz)
Sitio en HTML/CSS/JS vanilla (sin bundler; usa Lenis y Lottie vía CDN):
- `index.html`, `styles.css`, `script.js`: landing principal con animaciones scroll, FAQ en acordeón, formulario de contacto y quiz de diagnóstico (envían leads a Web3Forms; el quiz además dispara un webhook en Google Apps Script) y widget del chatbot **PlayBot** que consulta `POST /api/chat` (con respuestas *fallback* locales si el endpoint no responde).
- `translations.js`: sistema bilingüe cliente (`es` / `en`) mediante `window.setLanguage` y mapeo de selectores (`domMap`).
- `cookie-banner.js`, `cookie-banner.css`: CMP propio (RGPD / LOPDGDD / LSSI-CE) bilingüe que bloquea Google Analytics (`G-J4QMT38XRH`) y GTM (`GTM-K4R7MPPZ`) hasta consentimiento expreso.
- Páginas legales: `aviso-legal.html`, `politica-de-privacidad.html`, `politica-de-cookies.html`, `terminos-y-condiciones.html`.
- Borrador, SEO y assets: `borrador.html` + `borrador-diseno.css` (borrador de diseño), `robots.txt`, `sitemap.xml`, `CNAME` (`playmatic.es`), `favicon.svg`, `playmatic-*.png`, `logo-seo.png`.
- `Dashboard_Analiticas.html`: panel estático con Chart.js generado automáticamente por `scripts/analytics-report.js` (excluido de crawlers en `robots.txt`).

### 2. Servidor de Webhook de Instagram (`src/`)
Servicio Node.js + Express en TypeScript (compila a `dist/` con `tsc`):
- `src/server.ts`: expone `GET /health`, `GET /webhook` (verificación de Meta devolviendo `hub.challenge`) y `POST /webhook` (responde `200 EVENT_RECEIVED` inmediatamente y procesa el payload en segundo plano).
- `src/config.ts`: carga `.env` (`PORT`, `META_VERIFY_TOKEN`, `META_APP_SECRET`, `META_PAGE_ACCESS_TOKEN`) y fija `META_GRAPH_API_VERSION = 'v20.0'`.
- `src/middleware/signature.middleware.ts`: verifica `X-Hub-Signature-256` / `X-Hub-Signature` con HMAC sobre `req.rawBody`. *Nota*: actualmente permite continuar (`next()`) con advertencia si falta la cabecera o la firma no coincide para facilitar pruebas desde el panel de Meta.
- `src/services/instagram.service.ts`: procesa eventos `instagram` / `page` (DMs reales en `entry.messaging` ignorando `is_echo`, y eventos de simulación en `entry.changes`) y responde mediante `POST https://graph.facebook.com/v20.0/me/messages`.
- `src/types/instagram.ts`: tipos TypeScript de payloads y respuestas de Meta Graph API.

### 3. Función serverless del Chatbot (`api/`)
- `api/chat.js`: Netlify Function (`export const handler`) accesible en `/api/chat`. Recibe `{ message, history }` por `POST` y llama a la API de **Groq** (`llama-3.3-70b-versatile`) usando `process.env.GROQ_API_KEY` con el prompt de sistema de PlayBot.

### 4. Scripts de analíticas y utilidades (`scripts/` y lanzadores en raíz)
- `scripts/analytics-report.js`: extrae métricas de los últimos 30 días de GA4 (`@google-analytics/data`, propiedad `529708391`) autenticándose con `scripts/credentials.json`; sincroniza una hoja de Google Sheets (`googleapis`), genera un respaldo Excel en `reports/backup_YYYY-MM-DD.xlsx` (`exceljs`) y sobrescribe `Dashboard_Analiticas.html`.
- `generar_reporte.bat` y `run_silent.vbs`: lanzadores para Windows del reporte de analíticas (`run_silent.vbs` usa una ruta local fija).
- `scripts/webhook-email.gs`: Google Apps Script (`doPost` / `doOptions`) que recibe los datos del quiz de diagnóstico, calcula la puntuación de eficiencia y envía el informe HTML vía `GmailApp`.
- `scripts/generate_logo.js` y `scripts/generate_favicon.js`: scripts puntuales con `puppeteer` (dependencia no declarada en `package.json`) para generar `playmatic-logo.png` y `favicon-playmatic.png`.

---

## Ejecución y Despliegue

### Comandos principales (`package.json`)
```bash
npm install        # Instalar dependencias
npm run dev        # Servidor webhook en desarrollo (tsx watch src/server.ts)
npm run build      # Compilar TypeScript (src/ -> dist/)
npm start          # Ejecutar servidor webhook compilado (node dist/server.js)
npm run report     # Ejecutar reporte de analíticas (node scripts/analytics-report.js)
```

### Variables de entorno y credenciales
- **Webhook (`src/`)**: definir en `.env` (ver `.env.example`): `PORT` (por defecto `3000`), `META_VERIFY_TOKEN`, `META_APP_SECRET`, `META_PAGE_ACCESS_TOKEN`. *(Nota: `.env.example` lista `GEMINI_API_KEY`, pero el chatbot actual usa `GROQ_API_KEY`.)*
- **Chatbot (`api/chat.js`)**: configurar `GROQ_API_KEY` en las variables de entorno de Netlify.
- **Analíticas (`scripts/analytics-report.js`)**: requiere `scripts/credentials.json` (cuenta de servicio de Google con permisos sobre GA4 y el Google Sheet).

### Despliegue
- **Web estática + `/api/chat` (Netlify)**: configurado en `netlify.toml` (`publish = "."`, `functions = "api"`), con redirecciones sin `.html` para las páginas legales y `/borrador`, y `/api/*` → `/.netlify/functions/:splat`. El dominio configurado en `CNAME` es `playmatic.es` (la web también contempla hosting estático puro mediante respuestas *fallback* en `script.js`).
- **Servidor webhook (`src/`)**: proceso Express persistente (no se despliega como función de Netlify); requiere un host Node.js propio o un túnel local para recibir eventos de Meta.
- **Email de diagnóstico (`scripts/webhook-email.gs`)**: desplegado de forma independiente como aplicación web en Google Apps Script.

---

## Normas de Trabajo

- **Idioma del proyecto**: español (documentación, comentarios, commits y textos por defecto). Si se añaden o modifican textos visibles de la web, mantener actualizados tanto `es` como `en` en `translations.js` (y en `cookie-banner.js` si afecta al banner de cookies).
- **Sin secretos en el repositorio**: nunca commitear claves, tokens ni credenciales. `.env`, `scripts/credentials.json`, `reports/`, `*.xlsx`, `dist/`, `.netlify/` y `node_modules/` están ignorados en `.gitignore`; mantener esas reglas intactas.
- **Cambios en la web estática**: no existe paso de compilación para el frontend. Al modificar `styles.css`, considerar actualizar el parámetro de versión en `index.html` (`styles.css?v=...`) para invalidar caché; si se añaden páginas, actualizar `netlify.toml` y `sitemap.xml` cuando corresponda.
- **Seguridad del webhook**: tener presente que `src/middleware/signature.middleware.ts` no bloquea actualmente firmas HMAC inválidas o ausentes; endurecerlo antes de exponerlo en producción estricta.
