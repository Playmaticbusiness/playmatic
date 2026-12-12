# Auditoría Técnica del Panel Frontend de Playmatic

> **Alcance auditado:** `frontend/src/app` (páginas `login`, `admin`, `dashboard` y sus secciones), `frontend/src/components`, `frontend/src/lib` y `frontend/package.json`.  
> **Fuera de alcance:** Backend, base de datos y flujo OAuth de Meta (incluyendo `frontend/src/app/oauth/meta/callback/page.tsx`, cubierto en otra auditoría).  
> **Metodología:** Revisión estática de solo lectura sobre el código fuente actual.

---

## 1. Pantallas existentes y qué hace cada una

El panel está construido sobre **Next.js App Router** (`frontend/src/app`) con dos entornos visuales separados (`/admin/*` para equipo Playmatic y `/dashboard/*` para restaurantes), una landing comercial en `/`, una pantalla de acceso en `/login` y un kit mínimo de componentes en `frontend/src/components/ui`.

### 1.1 Estructura global y acceso
- **`frontend/src/app/layout.tsx`**: Layout raíz (`lang="es"`, tema oscuro fijo `#121316`, tipografías Google `Inter` y `Orbitron`, metadatos y favicons).
- **`frontend/src/app/page.tsx`**: Landing comercial estática de *Playmatic Hospitality AI* (hero, métricas de marketing estáticas `< 2.5s`, `0%`, `24/7`, bloques de valor y enlaces a `/login` y `/dashboard/reservations`). No consume API.
- **`frontend/src/app/login/page.tsx`**: Pantalla de inicio de sesión con selector de modo **"Acceso Restaurante"** vs **"Admin Clientes"**. Envía email, contraseña y (en modo restaurante) un `tenant_slug` opcional para cuentas multi-local. Redirige a `/admin/clients` o `/dashboard/reservations` según la pestaña activa en el formulario.
- **`frontend/src/app/oauth/meta/callback/page.tsx`**: Existe en el árbol de rutas, pero **no se audita** por quedar fuera de alcance (cubierto por la auditoría de OAuth Meta).

### 1.2 Consola Super-Admin (`/admin`)
- **`frontend/src/app/admin/page.tsx`**: Redirección directa (`redirect("/admin/clients")`).
- **`frontend/src/app/admin/layout.tsx`**: Contenedor *"PLAYMATIC HQ"* con barra lateral dedicada (`Cartera de Clientes`), tarjeta de perfil con etiqueta fija `"Super-Admin Playmatic"` y cierre de sesión. Inyecta `DashboardContext` (`frontend/src/lib/dashboardContext.ts`) con `realtimeStatus: "CONNECTED"` estático (no abre stream SSE).
- **`frontend/src/app/admin/clients/page.tsx`**: Pantalla principal de administración multi-tenant (**admin/clientes**). Permite:
  - Visualizar 4 KPIs globales de la red (restaurantes totales/activos, cuentas Meta conectadas, usuarios habilitados y reservas totales).
  - **Alta de nuevo restaurante** (Modal 1): nombre comercial, teléfono, aforo máximo simultáneo, opción de sembrar horarios/mesas por defecto, creación de usuario `OWNER` con generador de contraseña y vinculación opcional inicial de canal Meta.
  - **Gestión de usuarios y contraseñas** (Modal 2): editar credenciales de un usuario existente o crear uno adicional (siempre con rol `OWNER` en L354) y mostrar banner copiable con las credenciales emitidas.
  - **Impersonación (`Entrar a su Panel`)**: cambia de tenant vía `POST /dashboard/clients/{id}/switch`, reemplaza los tokens en el cliente y navega a `/dashboard/reservations`.
  - **Suspender / Reactivar** (`PATCH /dashboard/clients/{id}`) y **Dar de Baja Definitiva** con modal de confirmación (`DELETE /dashboard/clients/{id}`).
  - **Gestión de canales Meta por cliente** (Modal 3, botones OAuth/autodetectar/desvincular y renovación masiva de tokens; el detalle técnico de OAuth Meta queda fuera de alcance).

### 1.3 Shell del Dashboard de Restaurante
- **`frontend/src/app/dashboard/layout.tsx`**: Shell operativo de cada local:
  - Sidebar colapsable + cajón móvil con las 6 secciones del restaurante y contadores en vivo en el menú (reservas activas de hoy y conversaciones en `HUMAN_HANDOFF`, refrescados por SSE).
  - Indicador del canal Meta principal vinculado en el pie del sidebar.
  - Barra superior con breadcrumbs, píldora de estado del bot (`Recepción Activa` / `En Pausa` → `/dashboard/settings#bot-toggle`), estado del stream SSE (`Tiempo Real` o botón manual `Reconectando`), selector informativo del local actual (solo lectura) y menú de usuario con logout.
- **`frontend/src/lib/dashboardContext.ts`**: Contexto React que expone `{ user, tenant, realtimeStatus, refreshTenant }` a todas las subpáginas de `/dashboard` y `/admin`.

### 1.4 Secciones del Dashboard (`/dashboard/*`)

| Sección | Archivo | Funcionalidad principal |
|---|---|---|
| **Reservas** | `frontend/src/app/dashboard/reservations/page.tsx` | Libro diario de reservas con 4 KPIs (activas, PAX, vía bot, sentadas), filtros por fecha (Hoy/Mañana/Todas/date), origen (Bot/Recepción), turno (Comida/Cena), estado y zona. Acciones rápidas por fila (`Sentar`, `No Show`, `Cancelar`, selector de estado), modal inspector/editor (PAX, notas/alérgenos y estado), modal de nueva reserva manual, botón de pausa de emergencia (`Cerrar Admisión Hoy`) y modal imprimible `Hoja de Sala / Cocina` (`window.print()`). Actualización en vivo por SSE. |
| **Conversaciones** | `frontend/src/app/dashboard/conversations/page.tsx` | Bandeja omnicanal en 2 paneles con búsqueda local (`@usuario`, nombre, teléfono, localizador) y filtro (`Todos`, `Auto`, `Manual`). Hilo de mensajes diferenciando cliente, bot y staff; botón `Tomar control` / `Reactivar respuestas` (`HUMAN_HANDOFF` ↔ `BOT_ACTIVE`); envío de respuestas manuales; franja superior con resumen de reserva vinculada, acción `Sentar mesa`, etiquetas de cliente habitual/no-show previo y drawer colapsable `Ficha del Cliente`. Actualización en vivo por SSE. |
| **Mesas (Plano de Sala)** | `frontend/src/app/dashboard/tables/page.tsx` | Vista visual tipo TPV por zonas con tarjetas de mesa + sillas proporcionales a `capacity_max` y 4 estados (`VACANT`, `RESERVED`, `OCCUPIED`, `INACTIVE`). Barra de ocupación en plazas, modo en vivo `"Turno Actual (Ahora)"` (SSE + polling cada 60 s) y simulación por fecha/hora o presets de turno. Drawer lateral con datos de reserva activa/próxima, reasignación a otra mesa libre compatible, cambio de estado (`COMPLETED`, `NO_SHOW`, `CANCELLED`), bloqueo/reactivación física de mesa (`is_active`) y modal de alta rápida de `Walk-in`. |
| **Menú (Carta y Alérgenos)** | `frontend/src/app/dashboard/menu/page.tsx` | Catálogo de platos y alérgenos persistido en `tenant.settings.menu_knowledge_items` vía `PATCH /dashboard/settings/tenant`. 3 KPIs (platos, aptos celíacos, agotados hoy), filtros por categoría, búsqueda textual, checkbox de agotados y celíacos. Permite crear platos (Modal), marcar/desmarcar disponibilidad (`86`), `"Reponer todos hoy"` y eliminar platos. **No permite editar platos existentes**. |
| **Ajustes** | `frontend/src/app/dashboard/settings/page.tsx` | Interruptor maestro del bot (`bot_globally_enabled`), visualización de canales conectados (Instagram/WhatsApp), formulario de reglas operativas (aforo máximo simultáneo, duración estándar de mesa, margen post-cierre), resumen **de solo lectura** de horarios de cocina (`operatingHours`), datos básicos del restaurante (nombre, zona horaria, email, teléfono) y campo de directrices para la IA (`system_prompt_override`). |
| **Analíticas** | `frontend/src/app/dashboard/analytics/page.tsx` | Cuadro de mando conectado a `GET /dashboard/analytics` con filtro de periodo (`7`, `30`, `90`, `365` días), simulador de ticket medio/PAX (`10–250 €`), exportación a **CSV** e impresión. Muestra 5 KPIs, captación fuera de horario con distribución por franja, ocupación por turno (Comida/Cena) y por zona, latencias de respuesta (Media/P50/P95/`<5s`) y reparto por canal, tasa de recurrencia con tabla de clientes habituales, demanda no cubierta y temas/platos/alérgenos más consultados. |

### 1.5 Componentes compartidos (`frontend/src/components/ui/`)
- **`Badge.tsx`**: Píldoras de estado (`default`, `success`, `warning`, `danger`, `info`, `purple`) + helper `getReservationStatusBadgeMeta`.
- **`Button.tsx`**: Botón con 6 variantes, 3 tamaños, iconos y estado `isLoading`.
- **`Input.tsx`**: Campo de texto con `label`, `leftIcon`, `error` y `helperText` accesibles vía `useId()`.
- **`Logo.tsx`**: Isotipo vectorial `P` + wordmark `PLAYMATIC` (`full`, `icon`, `wordmark`). Declara props `theme` y `useAsset` sin usar.
- **`Modal.tsx`**: Diálogo modal con cierre por `Escape`, pero **sin focus trap, sin cierre al hacer clic fuera y sin contenedor interno con scroll** (en pantallas pequeñas los modales largos de `admin/clients/page.tsx` pueden desbordarse).
- **`index.ts`**: Barrel export de los 5 componentes.

## 2-5. Autenticación, cliente API, madurez y faltantes (completado por Muse)

El agente que redactaba este informe se cortó por red tras la sección 1; esta
parte la completó Muse revisando `frontend/src/lib` directamente.

- **Autenticación**: tokens de acceso y refresco guardados en `localStorage`
  (`frontend/src/lib/api.ts`). Funciona, pero cualquier XSS podría leerlos;
  para producción sería preferible cookie `httpOnly`. Hay impersonación de
  tenant desde el admin y login con modo restaurante/admin.
- **Cliente API**: URL base por `NEXT_PUBLIC_API_URL` con fallback a
  `http://localhost:8000/api/v1`. Tiempo real por SSE con una única conexión
  `EventSource` multiplexada por pestaña (`frontend/src/lib/useRealtime.ts`).
- **Madurez**: Next.js 15 + React 19, dependencias mínimas (lucide-react,
  Tailwind 3). Las pantallas consumen la API real del backend; la landing es
  estática con métricas de marketing. Limitaciones detectadas: menú sin
  edición de platos, horarios de cocina de solo lectura en ajustes, modales
  sin focus trap ni scroll interno, estado realtime estático en el admin.
- **Para un cliente piloto falta**: desplegar frontend+backend con HTTPS,
  crear el primer tenant y usuario, conectar su canal Meta, revisar el
  almacenamiento de tokens y probar el flujo completo con datos reales.
